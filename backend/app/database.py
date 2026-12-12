from collections.abc import Generator
import logging
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings
from app.utils.env import resolve_sqlite_path

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Shared SQLAlchemy declarative base for all ORM models."""


def build_engine(database_url: str, *, allow_memory: bool = False) -> tuple[Engine, Path | None]:
    """Create a SQLAlchemy engine for SQLite with foreign key enforcement."""
    resolved_path = resolve_sqlite_path(database_url, allow_memory=allow_memory)
    engine_url = f"sqlite:///{resolved_path.as_posix()}" if resolved_path else database_url

    engine = create_engine(
        engine_url,
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine, resolved_path


_settings = get_settings()
engine, resolved_db_path = build_engine(_settings.database_url)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


def get_db() -> Generator[Session, None, None]:
    """Yield a scoped SQLAlchemy session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(target_engine: Engine | None = None, db_path: Path | None = None) -> None:
    """Create tables and verify SQLite write connectivity."""
    active_engine = target_engine or engine
    active_path = db_path if target_engine is not None else resolved_db_path

    # Import models so SQLAlchemy registers all tables on Base.metadata.
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=active_engine)

    with active_engine.begin() as connection:
        connection.execute(text("SELECT 1"))
        connection.execute(text("CREATE TABLE IF NOT EXISTS _health_probe (id INTEGER PRIMARY KEY)"))
        connection.execute(text("DROP TABLE IF EXISTS _health_probe"))

    if active_path is not None:
        logger.info("SQLite database ready at %s", active_path)
    else:
        logger.info("SQLite database ready (in-memory)")
