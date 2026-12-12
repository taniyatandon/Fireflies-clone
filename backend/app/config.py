from functools import lru_cache
import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

from app.utils.env import parse_cors_origins

BACKEND_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(BACKEND_ROOT / ".env")


class Settings(BaseModel):
    app_name: str
    app_env: str
    database_url: str
    cors_origins: list[str]


@lru_cache
def get_settings() -> Settings:
    """Load and validate application settings from environment variables."""
    app_name = os.getenv("APP_NAME", "Fireflies Clone API").strip()
    app_env = os.getenv("APP_ENV", "development").strip()
    database_url = os.getenv("DATABASE_URL", "sqlite:///./data/app.db").strip()
    raw_cors = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")

    return Settings(
        app_name=app_name,
        app_env=app_env,
        database_url=database_url,
        cors_origins=parse_cors_origins(raw_cors),
    )
