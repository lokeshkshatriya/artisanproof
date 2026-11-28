"""Simulated NFC tag module for ArtisanProof.

IMPORTANT:
In production, the per-tag cryptographic key and rolling counter live inside
an NXP NTAG 424 DNA chip, and the simulator stands in for the physical chip.
The server verifier (app/verifier.py) MUST NEVER import or call this module.
"""

import sqlite3
from typing import Any

from app.crypto import build_scan_url, compute_signature, derive_tag_key


def _get_tag_row(conn: sqlite3.Connection, tag_id: str) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT tag_id, product_id, uid, sim_counter, last_verified_counter
        FROM tags
        WHERE tag_id = ?
        """,
        (tag_id,),
    ).fetchone()


def tap_tag(
    conn: sqlite3.Connection,
    tag_id: str,
    *,
    master_key: str | bytes,
    base_url: str,
) -> dict[str, Any] | None:
    """Simulate a physical NFC tap: increment sim_counter and sign the payload."""
    cur = conn.execute(
        """
        UPDATE tags
        SET sim_counter = sim_counter + 1
        WHERE tag_id = ?
        """,
        (tag_id,),
    )
    if cur.rowcount == 0:
        return None
    conn.commit()

    row = _get_tag_row(conn, tag_id)
    if row is None:
        return None

    counter = int(row["sim_counter"])
    tag_key = derive_tag_key(master_key, row["uid"])
    signature = compute_signature(tag_key, tag_id, counter)
    url = build_scan_url(base_url, tag_id, counter, signature)
    return {
        "tag_id": tag_id,
        "counter": counter,
        "url": url,
        "mode": "tap",
    }


def replay_tag(
    conn: sqlite3.Connection,
    tag_id: str,
    *,
    master_key: str | bytes,
    base_url: str,
) -> dict[str, Any] | None:
    """Simulate replaying an old valid code using last_verified_counter."""
    row = _get_tag_row(conn, tag_id)
    if row is None:
        return None

    old_counter = int(row["last_verified_counter"])
    tag_key = derive_tag_key(master_key, row["uid"])
    signature = compute_signature(tag_key, tag_id, old_counter)
    url = build_scan_url(base_url, tag_id, old_counter, signature)
    return {
        "tag_id": tag_id,
        "counter": old_counter,
        "url": url,
        "mode": "replay",
    }


def tamper_tag(
    conn: sqlite3.Connection,
    tag_id: str,
    *,
    master_key: str | bytes,
    base_url: str,
) -> dict[str, Any] | None:
    """Simulate a forged/tampered tag URL: valid fresh counter with modified signature."""
    row = _get_tag_row(conn, tag_id)
    if row is None:
        return None

    counter = max(int(row["sim_counter"]), int(row["last_verified_counter"]) + 1)
    if counter == 0:
        counter = 1

    tag_key = derive_tag_key(master_key, row["uid"])
    valid_sig = compute_signature(tag_key, tag_id, counter)
    tampered_char = "A" if valid_sig[0] != "A" else "B"
    tampered_sig = tampered_char + valid_sig[1:]

    url = build_scan_url(base_url, tag_id, counter, tampered_sig)
    return {
        "tag_id": tag_id,
        "counter": counter,
        "url": url,
        "mode": "tamper",
    }
