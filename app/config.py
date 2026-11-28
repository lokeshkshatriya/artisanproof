"""Application configuration loaded from environment / .env."""

from dataclasses import dataclass
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    master_key: str
    base_url: str
    jump_threshold: int
    database_path: Path
    upload_dir: Path


def get_settings() -> Settings:
    """Return current configuration from environment variables."""
    master_key = os.getenv("MASTER_KEY", "dev-insecure-master-key-change-me")
    base_url = (
        os.getenv("BASE_URL")
        or os.getenv("RENDER_EXTERNAL_URL")
        or "http://localhost:8000"
    ).rstrip("/")
    jump_threshold = int(os.getenv("JUMP_THRESHOLD", "5"))
    db_raw = os.getenv("DATABASE_PATH", "artisanproof.db")
    db_path = Path(db_raw) if Path(db_raw).is_absolute() else BASE_DIR / db_raw
    upload_dir = BASE_DIR / "static" / "uploads"
    return Settings(
        master_key=master_key,
        base_url=base_url,
        jump_threshold=jump_threshold,
        database_path=db_path,
        upload_dir=upload_dir,
    )
