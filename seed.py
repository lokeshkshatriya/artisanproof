"""Seed ArtisanProof with 3 sample Indian craft products and placeholder images."""

from datetime import datetime, timezone
from pathlib import Path
import secrets

from PIL import Image, ImageDraw

from app.config import BASE_DIR, get_settings
from app.db import db_session, init_db

SAMPLE_PRODUCTS = [
    {
        "tag_id": "tag_gamucha_01",
        "uid": "04A1B2C3D4E501",
        "name": "Assam Handloom Gamucha",
        "artisan": "Meera Devi",
        "craft": "Handloom Cotton Weaving",
        "story": (
            "Handwoven on a traditional throw-shuttle pit loom in Sualkuchi, Assam, "
            "using unbleached cotton yarn and classic red phulam floral motifs."
        ),
        "filename": "seed_gamucha.png",
        "palette": ("#fdf6ec", "#b91c1c", "#1e3a5f"),
        "label": "GAMUCHA",
    },
    {
        "tag_id": "tag_kalamkari_02",
        "uid": "04A1B2C3D4E502",
        "name": "Srikalahasti Kalamkari Stole",
        "artisan": "Raghavendra Rao",
        "craft": "Natural-Dye Kalamkari",
        "story": (
            "Hand-drawn with a bamboo kalam pen and dyed using myrobalan, jaggery, "
            "indigo, and madder root over 18 meticulous stages in Andhra Pradesh."
        ),
        "filename": "seed_kalamkari.png",
        "palette": ("#f5efe6", "#1e3a5f", "#b45309"),
        "label": "KALAMKARI",
    },
    {
        "tag_id": "tag_kondapalli_03",
        "uid": "04A1B2C3D4E503",
        "name": "Kondapalli Wooden Toy Set",
        "artisan": "Lakshmi Narayana",
        "craft": "Tella Poniki Woodcraft",
        "story": (
            "Carved from lightweight Tella Poniki softwood in Kondapalli village, "
            "joined with tamarind-seed paste and painted with natural mineral pigments."
        ),
        "filename": "seed_kondapalli.png",
        "palette": ("#fef3c7", "#065f46", "#b45309"),
        "label": "KONDAPALLI",
    },
]


def ensure_pwa_icons(icons_dir: Path) -> None:
    """Create 192x192 and 512x512 PWA app icons."""
    icons_dir.mkdir(parents=True, exist_ok=True)
    for size in (192, 512):
        path = icons_dir / f"icon-{size}.png"
        img = Image.new("RGB", (size, size), "#1e3a5f")
        draw = ImageDraw.Draw(img)
        pad = size // 8
        draw.rounded_rectangle(
            [pad, pad, size - pad, size - pad],
            radius=size // 6,
            outline="#f59e0b",
            width=max(4, size // 28),
        )
        cx, cy = size // 2, size // 2
        r = size // 5
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill="#b45309")
        r2 = size // 10
        draw.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], fill="#faf8f5")
        img.save(path, "PNG")


def create_placeholder_photo(dest: Path, palette: tuple[str, str, str], label: str) -> None:
    """Generate a clean decorative craft placeholder image."""
    bg, primary, secondary = palette
    w, h = 640, 480
    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)

    # Woven / geometric craft border pattern
    for x in range(0, w, 40):
        color = primary if (x // 40) % 2 == 0 else secondary
        draw.rectangle([x, 0, x + 36, 28], fill=color)
        draw.rectangle([x, h - 28, x + 36, h], fill=color)

    draw.rounded_rectangle([56, 68, w - 56, h - 68], radius=24, outline=primary, width=6)
    draw.ellipse([w // 2 - 70, h // 2 - 90, w // 2 + 70, h // 2 + 50], fill=primary)
    draw.ellipse([w // 2 - 42, h // 2 - 62, w // 2 + 42, h // 2 + 22], fill=bg)
    draw.ellipse([w // 2 - 20, h // 2 - 40, w // 2 + 20, h // 2], fill=secondary)

    text_w = len(label) * 6
    draw.text((w // 2 - text_w // 2, h // 2 + 78), label, fill=primary)
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, "PNG")


def seed() -> None:
    settings = get_settings()
    init_db(settings.database_path)
    ensure_pwa_icons(BASE_DIR / "static" / "icons")
    settings.upload_dir.mkdir(parents=True, exist_ok=True)

    now = datetime.now(timezone.utc).isoformat()
    inserted = 0

    with db_session(settings.database_path) as conn:
        for item in SAMPLE_PRODUCTS:
            photo_dest = settings.upload_dir / item["filename"]
            if not photo_dest.exists():
                create_placeholder_photo(photo_dest, item["palette"], item["label"])
            photo_rel = f"/static/uploads/{item['filename']}"

            existing = conn.execute(
                "SELECT tag_id FROM tags WHERE tag_id = ?", (item["tag_id"],)
            ).fetchone()
            if existing is not None:
                continue

            cur = conn.execute(
                """
                INSERT INTO products (name, artisan, craft, story, photo_path, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (item["name"], item["artisan"], item["craft"], item["story"], photo_rel, now),
            )
            product_id = cur.lastrowid
            conn.execute(
                """
                INSERT INTO tags (tag_id, product_id, uid, sim_counter, last_verified_counter, created_at)
                VALUES (?, ?, ?, 0, 0, ?)
                """,
                (item["tag_id"], product_id, item["uid"], now),
            )
            inserted += 1

        conn.commit()

    print(f"Seed complete. Added {inserted} sample product(s) (skipped existing).")


if __name__ == "__main__":
    seed()
