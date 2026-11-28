"""Server-side cryptographic verification for ArtisanProof.

This module verifies rolling-counter tag payloads independently and NEVER
imports or calls any simulator code (tag_sim.py).
"""

from datetime import datetime, timezone
import re
import sqlite3
from typing import Any

from app.crypto import compute_signature, constant_time_equals, derive_tag_key

_COUNTER_RE = re.compile(r"^[0-9]+$")
_MAX_SQLITE_INT = (1 << 63) - 1


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_counter(raw_counter: str | int | None) -> int | None:
    """Parse counter as a non-negative 64-bit integer, or return None if malformed."""
    if raw_counter is None or isinstance(raw_counter, bool):
        return None
    if isinstance(raw_counter, int):
        return raw_counter if 0 <= raw_counter <= _MAX_SQLITE_INT else None
    if isinstance(raw_counter, str):
        if not _COUNTER_RE.match(raw_counter):
            return None
        val = int(raw_counter)
        return val if 0 <= val <= _MAX_SQLITE_INT else None
    return None


def _row_to_product(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["product_id"],
        "name": row["name"],
        "artisan": row["artisan"],
        "craft": row["craft"],
        "story": row["story"],
        "photo_path": row["photo_path"],
        "created_at": row["product_created_at"],
        "tag_id": row["tag_id"],
    }


def _log_scan(
    conn: sqlite3.Connection,
    *,
    tag_id: str | None,
    counter: int | None,
    result: str,
    flag: str | None,
    user_agent: str | None,
) -> None:
    conn.execute(
        """
        INSERT INTO scans (tag_id, counter, result, flag, ts, user_agent)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (tag_id, counter, result, flag, _utc_now_iso(), (user_agent or "")[:512]),
    )


def verify_scan(
    conn: sqlite3.Connection,
    t: str | None,
    c: str | int | None,
    s: str | None,
    *,
    master_key: str | bytes,
    jump_threshold: int = 5,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Verify a scanned tag payload and log every attempt (including failures).

    Steps:
    1. Parse t, c, s. Missing or malformed -> INVALID.
    2. Look up tag. Unknown tag -> INVALID.
    3. Recompute HMAC signature and compare with hmac.compare_digest. Mismatch -> INVALID.
    4. If c <= last_verified_counter -> REPLAY.
    5. Atomically update last_verified_counter = c (WHERE last_verified_counter < c).
    6. If c - prev_counter > jump_threshold, return GENUINE with flag 'large counter jump'.
    7. Log every scan to the scans table.
    """
    parsed_counter = _parse_counter(c)
    tag_id = t if isinstance(t, str) and t and len(t) <= 128 and t.strip() == t else None
    sig = s if isinstance(s, str) and s and len(s) <= 128 and s.strip() == s else None

    if tag_id is None or parsed_counter is None or sig is None:
        safe_tag = t[:128] if isinstance(t, str) and t else None
        _log_scan(
            conn,
            tag_id=safe_tag,
            counter=parsed_counter,
            result="INVALID",
            flag=None,
            user_agent=user_agent,
        )
        conn.commit()
        return {
            "result": "INVALID",
            "flag": None,
            "product": None,
            "counter": parsed_counter,
            "reason": "Missing or malformed scan parameters.",
        }

    row = conn.execute(
        """
        SELECT
            t.tag_id,
            t.uid,
            t.last_verified_counter,
            p.id AS product_id,
            p.name,
            p.artisan,
            p.craft,
            p.story,
            p.photo_path,
            p.created_at AS product_created_at
        FROM tags t
        JOIN products p ON p.id = t.product_id
        WHERE t.tag_id = ?
        """,
        (tag_id,),
    ).fetchone()

    if row is None:
        _log_scan(
            conn,
            tag_id=tag_id,
            counter=parsed_counter,
            result="INVALID",
            flag=None,
            user_agent=user_agent,
        )
        conn.commit()
        return {
            "result": "INVALID",
            "flag": None,
            "product": None,
            "counter": parsed_counter,
            "reason": "Unknown tag ID. This tag is not registered.",
        }

    product = _row_to_product(row)
    tag_key = derive_tag_key(master_key, row["uid"])
    expected_sig = compute_signature(tag_key, row["tag_id"], parsed_counter)

    if not constant_time_equals(expected_sig, sig):
        _log_scan(
            conn,
            tag_id=tag_id,
            counter=parsed_counter,
            result="INVALID",
            flag=None,
            user_agent=user_agent,
        )
        conn.commit()
        return {
            "result": "INVALID",
            "flag": None,
            "product": None,
            "counter": parsed_counter,
            "reason": "Signature mismatch. The tag code may be tampered or forged.",
        }

    prev_counter = int(row["last_verified_counter"])
    if parsed_counter <= prev_counter:
        _log_scan(
            conn,
            tag_id=tag_id,
            counter=parsed_counter,
            result="REPLAY",
            flag=None,
            user_agent=user_agent,
        )
        conn.commit()
        return {
            "result": "REPLAY",
            "flag": None,
            "product": product,
            "counter": parsed_counter,
            "reason": (
                f"Replay detected: counter {parsed_counter} is not newer than "
                f"last verified counter {prev_counter}."
            ),
        }

    cur = conn.execute(
        """
        UPDATE tags
        SET last_verified_counter = ?
        WHERE tag_id = ? AND last_verified_counter < ?
        """,
        (parsed_counter, tag_id, parsed_counter),
    )
    if cur.rowcount == 0:
        _log_scan(
            conn,
            tag_id=tag_id,
            counter=parsed_counter,
            result="REPLAY",
            flag=None,
            user_agent=user_agent,
        )
        conn.commit()
        return {
            "result": "REPLAY",
            "flag": None,
            "product": product,
            "counter": parsed_counter,
            "reason": "Concurrent replay detected: counter already verified.",
        }

    flag = "large counter jump" if (parsed_counter - prev_counter) > jump_threshold else None
    _log_scan(
        conn,
        tag_id=tag_id,
        counter=parsed_counter,
        result="GENUINE",
        flag=flag,
        user_agent=user_agent,
    )
    conn.commit()

    reason = (
        "Authentic product verified, but counter jumped by "
        f"{parsed_counter - prev_counter} (tag may have been scanned by other apps)."
        if flag
        else "Authentic artisan product verified with a fresh cryptographic counter."
    )
    return {
        "result": "GENUINE",
        "flag": flag,
        "product": product,
        "counter": parsed_counter,
        "reason": reason,
    }
