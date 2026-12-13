from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.database import build_engine, get_db, init_db
from app.main import create_app
from app.seed import seed_database


@pytest.fixture(autouse=True)
def _disable_live_llm_by_default(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Keep automated tests offline and deterministic unless a test explicitly enables or mocks LLM."""
    monkeypatch.setenv("LLM_ENABLED", "false")
    get_settings.cache_clear()
    try:
        yield
    finally:
        get_settings.cache_clear()


@pytest.fixture()
def test_db_session_factory(tmp_path: Path):
    db_file = tmp_path / "test_app.db"
    test_engine, test_path = build_engine(f"sqlite:///{db_file.as_posix()}")
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, class_=Session
    )
    init_db(target_engine=test_engine, db_path=test_path)

    with TestingSessionLocal() as db:
        seed_database(db)

    try:
        yield TestingSessionLocal, test_engine
    finally:
        test_engine.dispose()


@pytest.fixture()
def client(test_db_session_factory) -> Generator[TestClient, None, None]:
    TestingSessionLocal, _ = test_db_session_factory
    app = create_app(init_db_on_startup=False)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
