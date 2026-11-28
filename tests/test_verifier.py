"""Unit tests for server-side cryptographic verification (verifier.py)."""

from datetime import datetime, timezone
from pathlib import Path
import sqlite3

import pytest

from app.crypto import compute_signature, derive_tag_key
from app.db import get_connection, init_db
from app.verifier import verify_scan

MASTER_KEY = "test-master-key-0123456789abcdef"
WRONG_KEY = "wrong-master-key-fedcba9876543210"
TAG_ID = "tag_test_001"
TAG_UID = "04A1B2C3D4E5F6"


@pytest.fixture()
def conn(tmp_path: Path) -> sqlite3.Connection:
    db_file = tmp_path / "test.db"
    init_db(db_file)
    connection = get_connection(db_file)
    now = datetime.now(timezone.utc).isoformat()
    cur = connection.execute(
        """
        INSERT INTO products (name, artisan, craft, story, photo_path, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            "Handloom Gamucha",
            "Meera Devi",
            "Handloom Weaving",
            "Woven on a pit loom in Assam.",
            None,
            now,
        ),
    )
    product_id = cur.lastrowid
    connection.execute(
        """
        INSERT INTO tags (tag_id, product_id, uid, sim_counter, last_verified_counter, created_at)
        VALUES (?, ?, ?, 0, 0, ?)
        """,
        (TAG_ID, product_id, TAG_UID, now),
    )
    connection.commit()
    try:
        yield connection
    finally:
        connection.close()


def _sign(counter: int, master_key: str = MASTER_KEY, tag_id: str = TAG_ID, uid: str = TAG_UID) -> str:
    key = derive_tag_key(master_key, uid)
    return compute_signature(key, tag_id, counter)


def test_valid_code_accepted(conn: sqlite3.Connection) -> None:
    sig = _sign(1)
    res = verify_scan(conn, TAG_ID, "1", sig, master_key=MASTER_KEY, jump_threshold=5)

    assert res["result"] == "GENUINE"
    assert res["flag"] is None
    assert res["counter"] == 1
    assert res["product"]["name"] == "Handloom Gamucha"

    row = conn.execute("SELECT last_verified_counter FROM tags WHERE tag_id = ?", (TAG_ID,)).fetchone()
    assert row["last_verified_counter"] == 1

    scans = conn.execute("SELECT * FROM scans").fetchall()
    assert len(scans) == 1
    assert scans[0]["result"] == "GENUINE"


def test_replay_rejected(conn: sqlite3.Connection) -> None:
    sig = _sign(1)
    first = verify_scan(conn, TAG_ID, "1", sig, master_key=MASTER_KEY)
    second = verify_scan(conn, TAG_ID, "1", sig, master_key=MASTER_KEY)

    assert first["result"] == "GENUINE"
    assert second["result"] == "REPLAY"
    assert second["product"] is not None

    scans = conn.execute("SELECT result FROM scans ORDER BY id").fetchall()
    assert [r["result"] for r in scans] == ["GENUINE", "REPLAY"]


def test_lower_counter_rejected(conn: sqlite3.Connection) -> None:
    sig5 = _sign(5)
    sig3 = _sign(3)

    res5 = verify_scan(conn, TAG_ID, "5", sig5, master_key=MASTER_KEY, jump_threshold=5)
    res3 = verify_scan(conn, TAG_ID, "3", sig3, master_key=MASTER_KEY, jump_threshold=5)

    assert res5["result"] == "GENUINE"
    assert res3["result"] == "REPLAY"
    row = conn.execute("SELECT last_verified_counter FROM tags WHERE tag_id = ?", (TAG_ID,)).fetchone()
    assert row["last_verified_counter"] == 5


def test_tampered_signature_rejected(conn: sqlite3.Connection) -> None:
    sig = _sign(1)
    tampered = ("A" if sig[0] != "A" else "B") + sig[1:]
    res = verify_scan(conn, TAG_ID, "1", tampered, master_key=MASTER_KEY)

    assert res["result"] == "INVALID"
    assert res["product"] is None

    row = conn.execute("SELECT last_verified_counter FROM tags WHERE tag_id = ?", (TAG_ID,)).fetchone()
    assert row["last_verified_counter"] == 0


def test_unknown_tag_rejected(conn: sqlite3.Connection) -> None:
    sig = _sign(1, tag_id="tag_unknown")
    res = verify_scan(conn, "tag_unknown", "1", sig, master_key=MASTER_KEY)

    assert res["result"] == "INVALID"
    assert res["product"] is None

    scans = conn.execute("SELECT tag_id, result FROM scans").fetchall()
    assert len(scans) == 1
    assert scans[0]["tag_id"] == "tag_unknown"
    assert scans[0]["result"] == "INVALID"


def test_counter_jump_flagged_but_accepted(conn: sqlite3.Connection) -> None:
    sig1 = _sign(1)
    assert verify_scan(conn, TAG_ID, "1", sig1, master_key=MASTER_KEY, jump_threshold=5)["result"] == "GENUINE"

    # Jump from 1 -> 8 is delta 7 > JUMP_THRESHOLD (5)
    sig8 = _sign(8)
    res8 = verify_scan(conn, TAG_ID, "8", sig8, master_key=MASTER_KEY, jump_threshold=5)

    assert res8["result"] == "GENUINE"
    assert res8["flag"] == "large counter jump"
    assert res8["counter"] == 8

    row = conn.execute("SELECT last_verified_counter FROM tags WHERE tag_id = ?", (TAG_ID,)).fetchone()
    assert row["last_verified_counter"] == 8


def test_wrong_master_key_fails(conn: sqlite3.Connection) -> None:
    sig_with_wrong_key = _sign(1, master_key=WRONG_KEY)
    res = verify_scan(conn, TAG_ID, "1", sig_with_wrong_key, master_key=MASTER_KEY)

    assert res["result"] == "INVALID"
    assert res["product"] is None


def test_malformed_parameters_rejected_and_logged(conn: sqlite3.Connection) -> None:
    res = verify_scan(conn, TAG_ID, "not-a-number", "abc", master_key=MASTER_KEY)
    assert res["result"] == "INVALID"

    res_missing = verify_scan(conn, None, None, None, master_key=MASTER_KEY)
    assert res_missing["result"] == "INVALID"

    scans = conn.execute("SELECT result FROM scans").fetchall()
    assert [r["result"] for r in scans] == ["INVALID", "INVALID"]
