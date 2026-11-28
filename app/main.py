"""FastAPI application entry point for ArtisanProof."""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
import secrets
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import BASE_DIR, Settings, get_settings
from app.db import db_session, init_db
from app import tag_sim, verifier

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
DEFAULT_SEEDED_TAG_IDS = frozenset(
    {"tag_gamucha_01", "tag_kalamkari_02", "tag_kondapalli_03"}
)


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = custom_settings or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_db(settings.database_path)
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        yield

    application = FastAPI(title="ArtisanProof", lifespan=lifespan)
    application.state.settings = settings

    static_dir = BASE_DIR / "static"
    static_dir.mkdir(parents=True, exist_ok=True)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)

    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
    application.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    def _get_cfg() -> Settings:
        return application.state.settings

    def _product_query_row_to_dict(row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "artisan": row["artisan"],
            "craft": row["craft"],
            "story": row["story"],
            "photo_path": row["photo_path"],
            "created_at": row["created_at"],
            "tag_id": row["tag_id"],
            "uid": row["uid"],
            "sim_counter": row["sim_counter"],
            "last_verified_counter": row["last_verified_counter"],
            "is_default": row["tag_id"] in DEFAULT_SEEDED_TAG_IDS,
        }

    # -------------------- HTML Pages --------------------

    @application.get("/", response_class=HTMLResponse)
    async def home_page(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request, "index.html", {"active_nav": "home"})

    @application.get("/how-it-works", response_class=HTMLResponse)
    async def how_it_works_page(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request, "how_it_works.html", {"active_nav": "how_it_works"}
        )

    @application.get("/register", response_class=HTMLResponse)
    async def register_page(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request, "register.html", {"active_nav": "register"})

    @application.get("/sim", response_class=HTMLResponse)
    async def simulator_page(request: Request) -> HTMLResponse:
        cfg = _get_cfg()
        return templates.TemplateResponse(
            request,
            "sim.html",
            {"active_nav": "sim", "base_url": cfg.base_url},
        )

    @application.get("/v", response_class=HTMLResponse)
    async def verify_page(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request, "verify.html", {"active_nav": "verify"})

    @application.get("/log", response_class=HTMLResponse)
    async def log_page(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request, "log.html", {"active_nav": "log"})

    @application.get("/sw.js")
    async def service_worker() -> FileResponse:
        return FileResponse(static_dir / "sw.js", media_type="application/javascript")

    @application.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    # -------------------- Product APIs --------------------

    @application.post("/api/products", status_code=201)
    async def create_product(
        name: str = Form(...),
        artisan: str = Form(...),
        craft: str = Form(...),
        story: str = Form(...),
        photo: UploadFile | None = File(None),
    ) -> dict[str, Any]:
        clean_name = name.strip()
        clean_artisan = artisan.strip()
        clean_craft = craft.strip()
        clean_story = story.strip()
        if not all([clean_name, clean_artisan, clean_craft, clean_story]):
            raise HTTPException(status_code=400, detail="Name, artisan, craft, and story are required.")

        cfg = _get_cfg()
        photo_path: str | None = None

        if photo and photo.filename:
            ext = Path(photo.filename).suffix.lower()
            if ext not in ALLOWED_IMAGE_EXTENSIONS:
                raise HTTPException(
                    status_code=400,
                    detail="Unsupported image format. Use JPG, PNG, WebP, or GIF.",
                )
            content = await photo.read()
            if len(content) > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=400, detail="Photo must be 5 MB or smaller.")
            if content:
                filename = f"{secrets.token_hex(12)}{ext}"
                dest = cfg.upload_dir / filename
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(content)
                photo_path = f"/static/uploads/{filename}"

        now = datetime.now(timezone.utc).isoformat()
        tag_id = f"tag_{secrets.token_hex(6)}"
        uid = secrets.token_hex(7).upper()

        with db_session(cfg.database_path) as conn:
            cur = conn.execute(
                """
                INSERT INTO products (name, artisan, craft, story, photo_path, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (clean_name, clean_artisan, clean_craft, clean_story, photo_path, now),
            )
            product_id = cur.lastrowid
            conn.execute(
                """
                INSERT INTO tags (tag_id, product_id, uid, sim_counter, last_verified_counter, created_at)
                VALUES (?, ?, ?, 0, 0, ?)
                """,
                (tag_id, product_id, uid, now),
            )
            conn.commit()
            row = conn.execute(
                """
                SELECT p.*, t.tag_id, t.uid, t.sim_counter, t.last_verified_counter
                FROM products p
                JOIN tags t ON t.product_id = p.id
                WHERE p.id = ?
                """,
                (product_id,),
            ).fetchone()

        return _product_query_row_to_dict(row)

    @application.get("/api/products")
    async def list_products(response: Response) -> list[dict[str, Any]]:
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        cfg = _get_cfg()
        with db_session(cfg.database_path) as conn:
            rows = conn.execute(
                """
                SELECT p.*, t.tag_id, t.uid, t.sim_counter, t.last_verified_counter
                FROM products p
                JOIN tags t ON t.product_id = p.id
                ORDER BY p.id DESC
                """
            ).fetchall()
        return [_product_query_row_to_dict(r) for r in rows]

    @application.get("/api/products/{product_id}")
    async def get_product(product_id: int) -> dict[str, Any]:
        cfg = _get_cfg()
        with db_session(cfg.database_path) as conn:
            row = conn.execute(
                """
                SELECT p.*, t.tag_id, t.uid, t.sim_counter, t.last_verified_counter
                FROM products p
                JOIN tags t ON t.product_id = p.id
                WHERE p.id = ?
                """,
                (product_id,),
            ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Product not found.")
        return _product_query_row_to_dict(row)

    @application.delete("/api/products/{product_id}")
    async def delete_product(product_id: int) -> dict[str, Any]:
        cfg = _get_cfg()
        with db_session(cfg.database_path) as conn:
            row = conn.execute(
                """
                SELECT p.id, p.photo_path, t.tag_id
                FROM products p
                JOIN tags t ON t.product_id = p.id
                WHERE p.id = ?
                """,
                (product_id,),
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Product not found.")
            if row["tag_id"] in DEFAULT_SEEDED_TAG_IDS:
                raise HTTPException(
                    status_code=403,
                    detail="Default sample products cannot be removed.",
                )
            conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
            conn.commit()

        photo_path = row["photo_path"]
        if photo_path and photo_path.startswith("/static/uploads/"):
            filename = Path(photo_path).name
            if not filename.startswith("seed_"):
                candidate = (cfg.upload_dir / filename).resolve()
                if candidate.parent == cfg.upload_dir.resolve() and candidate.is_file():
                    candidate.unlink(missing_ok=True)

        return {"deleted": True, "id": product_id, "tag_id": row["tag_id"]}

    @application.get("/api/products/{product_id}/scans")
    async def get_product_scans(product_id: int) -> list[dict[str, Any]]:
        cfg = _get_cfg()
        with db_session(cfg.database_path) as conn:
            exists = conn.execute("SELECT 1 FROM products WHERE id = ?", (product_id,)).fetchone()
            if exists is None:
                raise HTTPException(status_code=404, detail="Product not found.")
            rows = conn.execute(
                """
                SELECT s.id, s.tag_id, s.counter, s.result, s.flag, s.ts, s.user_agent
                FROM scans s
                JOIN tags t ON t.tag_id = s.tag_id
                WHERE t.product_id = ?
                ORDER BY s.id DESC
                """,
                (product_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    # -------------------- Verification API --------------------

    @application.get("/api/verify")
    async def verify_endpoint(
        request: Request,
        t: str | None = Query(default=None),
        c: str | None = Query(default=None),
        s: str | None = Query(default=None),
    ) -> dict[str, Any]:
        cfg = _get_cfg()
        user_agent = request.headers.get("user-agent", "")
        with db_session(cfg.database_path) as conn:
            return verifier.verify_scan(
                conn,
                t,
                c,
                s,
                master_key=cfg.master_key,
                jump_threshold=cfg.jump_threshold,
                user_agent=user_agent,
            )

    @application.get("/api/scans")
    async def list_scans(
        result: str | None = Query(default=None),
        flagged: bool = Query(default=False),
    ) -> list[dict[str, Any]]:
        cfg = _get_cfg()
        clauses = []
        params: list[Any] = []
        if result:
            clauses.append("s.result = ?")
            params.append(result.upper())
        if flagged:
            clauses.append("s.flag IS NOT NULL")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with db_session(cfg.database_path) as conn:
            rows = conn.execute(
                f"""
                SELECT
                    s.id,
                    s.tag_id,
                    s.counter,
                    s.result,
                    s.flag,
                    s.ts,
                    s.user_agent,
                    p.id AS product_id,
                    p.name AS product_name,
                    p.artisan AS product_artisan
                FROM scans s
                LEFT JOIN tags t ON t.tag_id = s.tag_id
                LEFT JOIN products p ON p.id = t.product_id
                {where_sql}
                ORDER BY s.id DESC
                LIMIT 250
                """,
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    # -------------------- Simulator APIs --------------------

    @application.post("/api/sim/{tag_id}/tap")
    async def sim_tap(tag_id: str) -> dict[str, Any]:
        cfg = _get_cfg()
        with db_session(cfg.database_path) as conn:
            res = tag_sim.tap_tag(
                conn,
                tag_id,
                master_key=cfg.master_key,
                base_url=cfg.base_url,
            )
        if res is None:
            raise HTTPException(status_code=404, detail="Tag not found.")
        return res

    @application.post("/api/sim/{tag_id}/replay")
    async def sim_replay(tag_id: str) -> dict[str, Any]:
        cfg = _get_cfg()
        with db_session(cfg.database_path) as conn:
            res = tag_sim.replay_tag(
                conn,
                tag_id,
                master_key=cfg.master_key,
                base_url=cfg.base_url,
            )
        if res is None:
            raise HTTPException(status_code=404, detail="Tag not found.")
        return res

    @application.post("/api/sim/{tag_id}/tamper")
    async def sim_tamper(tag_id: str) -> dict[str, Any]:
        cfg = _get_cfg()
        with db_session(cfg.database_path) as conn:
            res = tag_sim.tamper_tag(
                conn,
                tag_id,
                master_key=cfg.master_key,
                base_url=cfg.base_url,
            )
        if res is None:
            raise HTTPException(status_code=404, detail="Tag not found.")
        return res

    return application


app = create_app()
