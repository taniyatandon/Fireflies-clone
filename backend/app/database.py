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


_ACTION_ITEM_ADDITIVE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("due_date", "VARCHAR(32)"),
    ("due_date_text", "VARCHAR(120)"),
    ("due_date_status", "VARCHAR(24)"),
    ("commitment_status", "VARCHAR(24) NOT NULL DEFAULT 'confirmed'"),
    ("source_segment_id", "INTEGER REFERENCES transcript_segments(id) ON DELETE SET NULL"),
    ("source_start_ms", "INTEGER"),
    ("is_user_edited", "BOOLEAN NOT NULL DEFAULT 0"),
)


def _migrate_action_items_table(connection) -> None:
    """Safely add nullable deadline/evidence columns to existing SQLite databases."""
    rows = connection.execute(text("PRAGMA table_info(action_items)")).fetchall()
    existing_cols = {row[1] for row in rows}
    if not existing_cols:
        return

    for col_name, col_ddl in _ACTION_ITEM_ADDITIVE_COLUMNS:
        if col_name not in existing_cols:
            connection.execute(text(f"ALTER TABLE action_items ADD COLUMN {col_name} {col_ddl}"))


_CHAPTER_ADDITIVE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("end_ms", "INTEGER"),
)


def _migrate_chapters_table(connection) -> None:
    """Safely add optional chapter end_ms column to existing SQLite databases."""
    rows = connection.execute(text("PRAGMA table_info(chapters)")).fetchall()
    existing_cols = {row[1] for row in rows}
    if not existing_cols:
        return

    for col_name, col_ddl in _CHAPTER_ADDITIVE_COLUMNS:
        if col_name not in existing_cols:
            connection.execute(text(f"ALTER TABLE chapters ADD COLUMN {col_name} {col_ddl}"))


def _migrate_channels_table(connection) -> None:
    """Safely add optional channel columns to existing SQLite databases."""
    rows = connection.execute(text("PRAGMA table_info(channels)")).fetchall()
    existing_cols = {row[1] for row in rows}
    if not existing_cols:
        return

    if "description" not in existing_cols:
        connection.execute(text("ALTER TABLE channels ADD COLUMN description TEXT"))


def init_db(target_engine: Engine | None = None, db_path: Path | None = None) -> None:
    """Create tables and verify SQLite write connectivity."""
    active_engine = target_engine or engine
    active_path = db_path if target_engine is not None else resolved_db_path

    # Import models so SQLAlchemy registers all tables on Base.metadata.
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=active_engine)

    with active_engine.begin() as connection:
        _migrate_channels_table(connection)
        _migrate_chapters_table(connection)
        _migrate_action_items_table(connection)
        connection.execute(text("SELECT 1"))
        connection.execute(text("CREATE TABLE IF NOT EXISTS _health_probe (id INTEGER PRIMARY KEY)"))
        connection.execute(text("DROP TABLE IF EXISTS _health_probe"))

    if active_path is not None:
        logger.info("SQLite database ready at %s", active_path)
    else:
        logger.info("SQLite database ready (in-memory)")
