from pathlib import Path
from urllib.parse import urlparse


def parse_cors_origins(raw_origins: str | None) -> list[str]:
    """Split comma-separated CORS origins and validate that at least one exists."""
    if not raw_origins or not raw_origins.strip():
        raise ValueError("CORS_ORIGINS must be set to a comma-separated list of origins.")
    origins = [origin.strip().rstrip("/") for origin in raw_origins.split(",") if origin.strip()]
    if not origins:
        raise ValueError("CORS_ORIGINS produced no valid origins.")
    return origins


def resolve_sqlite_path(database_url: str, *, allow_memory: bool = False) -> Path | None:
    """Validate a SQLite DATABASE_URL and ensure its parent directory exists."""
    if not database_url or not database_url.strip():
        raise ValueError("DATABASE_URL is required.")

    parsed = urlparse(database_url)
    if parsed.scheme != "sqlite":
        raise ValueError("DATABASE_URL must use the sqlite:// scheme.")

    if database_url in {"sqlite:///:memory:", "sqlite://"}:
        if not allow_memory:
            raise ValueError("In-memory SQLite (:memory:) is not allowed outside tests.")
        return None

    if not database_url.startswith("sqlite:///"):
        raise ValueError("SQLite DATABASE_URL must start with sqlite:///")

    raw_path = database_url[len("sqlite:///") :]
    if not raw_path or raw_path == ":memory:":
        if not allow_memory:
            raise ValueError("In-memory SQLite (:memory:) is not allowed outside tests.")
        return None

    db_path = Path(raw_path)
    if not db_path.is_absolute():
        backend_root = Path(__file__).resolve().parents[2]
        db_path = (backend_root / db_path).resolve()

    db_path.parent.mkdir(parents=True, exist_ok=True)
    return db_path
