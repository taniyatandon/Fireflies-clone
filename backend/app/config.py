from functools import lru_cache
import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

from app.utils.env import parse_cors_origins

BACKEND_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_ROOT / ".env")


def _optional_env(name: str) -> str | None:
    val = os.getenv(name, "").strip()
    return val or None


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _float_env(name: str, default: float, *, minimum: float = 0.5) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(minimum, float(raw))
    except ValueError:
        return default


def _int_env(name: str, default: int, *, minimum: int = 0, maximum: int = 3) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return min(maximum, max(minimum, int(raw)))
    except ValueError:
        return default


class Settings(BaseModel):
    app_name: str
    app_env: str
    database_url: str
    cors_origins: list[str]
    llm_enabled: bool = True
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    ollama_base_url: str | None = None
    ollama_model: str | None = None
    llm_timeout_seconds: float = 30.0
    ollama_connect_timeout_seconds: float = 1.5
    llm_max_retries: int = 1


@lru_cache
def get_settings() -> Settings:
    """Load and validate application settings from environment variables."""
    app_name = os.getenv("APP_NAME", "Fireflies Clone API").strip()
    app_env = os.getenv("APP_ENV", "development").strip()
    database_url = os.getenv("DATABASE_URL", "sqlite:///./data/app.db").strip()
    raw_cors = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")

    gemini_api_key = _optional_env("GEMINI_API_KEY") or _optional_env("GOOGLE_API_KEY")
    gemini_model = _optional_env("GEMINI_MODEL") or "gemini-3.5-flash-lite"
    gemini_base_url = (_optional_env("GEMINI_BASE_URL") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")

    raw_ollama_url = _optional_env("OLLAMA_BASE_URL") or _optional_env("OLLAMA_HOST")
    ollama_base_url = raw_ollama_url.rstrip("/") if raw_ollama_url else None
    ollama_model = _optional_env("OLLAMA_MODEL")

    return Settings(
        app_name=app_name,
        app_env=app_env,
        database_url=database_url,
        cors_origins=parse_cors_origins(raw_cors),
        llm_enabled=_bool_env("LLM_ENABLED", True),
        gemini_api_key=gemini_api_key,
        gemini_model=gemini_model,
        gemini_base_url=gemini_base_url,
        ollama_base_url=ollama_base_url,
        ollama_model=ollama_model,
        llm_timeout_seconds=_float_env("LLM_TIMEOUT_SECONDS", 30.0, minimum=1.0),
        ollama_connect_timeout_seconds=_float_env("OLLAMA_CONNECT_TIMEOUT_SECONDS", 1.5, minimum=0.2),
        llm_max_retries=_int_env("LLM_MAX_RETRIES", 1, minimum=0, maximum=3),
    )
