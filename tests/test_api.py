"""End-to-end API and page tests for ArtisanProof."""

from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    cfg = Settings(
        master_key="api-test-master-key-0123456789abcdef",
        base_url="http://192.168.1.50:8000",
        jump_threshold=5,
        database_path=tmp_path / "api_test.db",
        upload_dir=tmp_path / "uploads",
    )
    app = create_app(cfg)
    with TestClient(app) as tc:
        yield tc


def _extract_params(scan_url: str) -> dict[str, str]:
    parsed = urlparse(scan_url)
    qs = parse_qs(parsed.query)
    return {k: v[0] for k, v in qs.items()}


def test_full_end_to_end_flow(client: TestClient) -> None:
    # 1. Register product
    reg = client.post(
        "/api/products",
        data={
            "name": "Pochampally Ikat Dupatta",
            "artisan": "Anitha Weaver",
            "craft": "Double Ikat",
            "story": "Hand-dyed and woven in Telangana.",
        },
    )
    assert reg.status_code == 201
    prod = reg.json()
    tag_id = prod["tag_id"]
    product_id = prod["id"]
    assert prod["sim_counter"] == 0
    assert prod["last_verified_counter"] == 0

    # 2. List & get product
    listed = client.get("/api/products")
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    fetched = client.get(f"/api/products/{product_id}")
    assert fetched.status_code == 200
    assert fetched.json()["tag_id"] == tag_id

    # 3. Tap tag -> verify -> GENUINE
    tap = client.post(f"/api/sim/{tag_id}/tap")
    assert tap.status_code == 200
    tap_data = tap.json()
    assert tap_data["counter"] == 1
    assert tap_data["url"].startswith("http://192.168.1.50:8000/v?")

    params1 = _extract_params(tap_data["url"])
    v1 = client.get("/api/verify", params=params1)
    assert v1.status_code == 200
    assert v1.json()["result"] == "GENUINE"
    assert v1.json()["flag"] is None
    assert v1.json()["product"]["name"] == "Pochampally Ikat Dupatta"

    # 4. Scan exact same QR again -> REPLAY
    v1_again = client.get("/api/verify", params=params1)
    assert v1_again.status_code == 200
    assert v1_again.json()["result"] == "REPLAY"

    # 5. Simulator replay button -> REPLAY
    rep = client.post(f"/api/sim/{tag_id}/replay")
    assert rep.status_code == 200
    v_rep = client.get("/api/verify", params=_extract_params(rep.json()["url"]))
    assert v_rep.json()["result"] == "REPLAY"

    # 6. Simulator tamper button -> INVALID
    tamper = client.post(f"/api/sim/{tag_id}/tamper")
    assert tamper.status_code == 200
    v_tamper = client.get("/api/verify", params=_extract_params(tamper.json()["url"]))
    assert v_tamper.json()["result"] == "INVALID"

    # 7. Scan history & /api/scans log
    history = client.get(f"/api/products/{product_id}/scans")
    assert history.status_code == 200
    assert [s["result"] for s in history.json()] == ["INVALID", "REPLAY", "REPLAY", "GENUINE"]

    replays_only = client.get("/api/scans", params={"result": "REPLAY"})
    assert replays_only.status_code == 200
    assert len(replays_only.json()) == 2


def test_pages_render(client: TestClient) -> None:
    for path in ["/", "/how-it-works", "/register", "/sim", "/v", "/log", "/sw.js"]:
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} returned {resp.status_code}"
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}


def test_delete_custom_product_allowed_but_default_protected(client: TestClient) -> None:
    # Create a custom product with an uploaded image
    reg = client.post(
        "/api/products",
        data={
            "name": "Custom Brass Lamp",
            "artisan": "Kiran",
            "craft": "Metalwork",
            "story": "Handcast brass oil lamp.",
        },
        files={"photo": ("lamp.png", b"fake-png-bytes", "image/png")},
    )
    assert reg.status_code == 201
    custom = reg.json()
    assert custom["is_default"] is False

    # Delete custom product -> 200
    deleted = client.delete(f"/api/products/{custom['id']}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert client.get(f"/api/products/{custom['id']}").status_code == 404

    # Insert a default seeded product directly and ensure deletion is blocked (403)
    from datetime import datetime, timezone
    from app.db import db_session

    db_path = client.app.state.settings.database_path
    now = datetime.now(timezone.utc).isoformat()
    with db_session(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO products (name, artisan, craft, story, photo_path, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("Assam Handloom Gamucha", "Meera Devi", "Handloom", "Sample story", None, now),
        )
        default_id = cur.lastrowid
        conn.execute(
            "INSERT INTO tags (tag_id, product_id, uid, sim_counter, last_verified_counter, created_at) VALUES (?, ?, ?, 0, 0, ?)",
            ("tag_gamucha_01", default_id, "04A1B2C3D4E501", now),
        )
        conn.commit()

    blocked = client.delete(f"/api/products/{default_id}")
    assert blocked.status_code == 403
    assert client.get(f"/api/products/{default_id}").status_code == 200
