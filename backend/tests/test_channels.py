import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.database import build_engine, init_db


def test_create_channel_success_description_and_slug_generation(client: TestClient) -> None:
    before_meetings = [(m["id"], m["channel"]["slug"]) for m in client.get("/api/meetings").json()]

    # 1. Create channel with description
    res = client.post(
        "/api/channels",
        json={"name": "  Customer   Calls  ", "description": "  Weekly enterprise discovery and onboarding calls.  "},
    )
    assert res.status_code == 201, res.text
    created = res.json()
    assert created["name"] == "Customer Calls"
    assert created["slug"] == "customer-calls"
    assert created["visibility"] == "public"
    assert created["description"] == "Weekly enterprise discovery and onboarding calls."

    # 2. Punctuation-rich name generates URL-safe slug and empty description persists as None
    res2 = client.post(
        "/api/channels",
        json={"name": "Q1 Launch & QA!", "description": "   "},
    )
    assert res2.status_code == 201, res2.text
    created2 = res2.json()
    assert created2["slug"] == "q1-launch-qa"
    assert created2["description"] is None

    # 3. Different name whose base slug collides gets a unique suffixed slug
    res3 = client.post(
        "/api/channels",
        json={"name": "Customer-Calls"},
    )
    assert res3.status_code == 201, res3.text
    assert res3.json()["slug"] == "customer-calls-2"

    # 4. Appears in GET /api/channels with persisted description
    channels = client.get("/api/channels").json()
    fetched = next(ch for ch in channels if ch["id"] == created["id"])
    assert fetched["name"] == "Customer Calls"
    assert fetched["slug"] == "customer-calls"
    assert fetched["description"] == "Weekly enterprise discovery and onboarding calls."

    # 5. Existing meetings and channel assignments remain completely unchanged
    after_meetings = [(m["id"], m["channel"]["slug"]) for m in client.get("/api/meetings").json()]
    assert after_meetings == before_meetings


def test_create_channel_validation_and_duplicate_rejection(client: TestClient) -> None:
    for bad_name in ("", "   "):
        empty_res = client.post("/api/channels", json={"name": bad_name})
        assert empty_res.status_code == 400
        assert empty_res.json()["detail"] == "Channel name is required."

    # Duplicate against seeded channel (case-insensitive)
    dup_seeded = client.post("/api/channels", json={"name": "  product "})
    assert dup_seeded.status_code == 409
    assert "already exists" in dup_seeded.json()["detail"].lower()

    # Duplicate against newly created channel (collapsed whitespace + case-insensitive)
    first = client.post("/api/channels", json={"name": "Design Critiques"})
    assert first.status_code == 201

    dup_created = client.post("/api/channels", json={"name": "design   critiques"})
    assert dup_created.status_code == 409
    assert "already exists" in dup_created.json()["detail"].lower()


def test_legacy_channels_migration_adds_description_without_data_loss(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_channels.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            name VARCHAR(120) NOT NULL,
            email VARCHAR(255) NOT NULL UNIQUE,
            job_title VARCHAR(120) NOT NULL,
            avatar_color VARCHAR(16) NOT NULL,
            created_at DATETIME NOT NULL
        );
        CREATE TABLE channels (
            id INTEGER PRIMARY KEY,
            name VARCHAR(80) NOT NULL,
            slug VARCHAR(80) NOT NULL UNIQUE,
            visibility VARCHAR(20) NOT NULL
        );
        CREATE TABLE meetings (
            id INTEGER PRIMARY KEY,
            owner_id INTEGER NOT NULL REFERENCES users(id),
            channel_id INTEGER NOT NULL REFERENCES channels(id),
            title VARCHAR(255) NOT NULL,
            started_at DATETIME NOT NULL,
            duration_seconds INTEGER NOT NULL,
            language VARCHAR(16) NOT NULL,
            source VARCHAR(32) NOT NULL,
            audio_url VARCHAR(512),
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        );
        INSERT INTO users VALUES (1, 'Alex Morgan', 'alex@example.com', 'Product Lead', '#6E49F2', '2026-12-12 00:00:00');
        INSERT INTO channels VALUES (1, 'Product', 'product', 'public');
        INSERT INTO meetings VALUES (7, 1, 1, 'Existing Channel Meeting', '2026-12-12 10:00:00', 16, 'en', 'upload', NULL, '2026-12-12 10:00:00', '2026-12-12 10:00:00');
        """
    )
    conn.commit()
    conn.close()

    engine, resolved = build_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        init_db(target_engine=engine, db_path=resolved)
    finally:
        engine.dispose()

    verify = sqlite3.connect(db_path)
    cols = {row[1] for row in verify.execute("PRAGMA table_info(channels)").fetchall()}
    assert "description" in cols
    ch_row = verify.execute("SELECT id, name, slug, description FROM channels WHERE id = 1").fetchone()
    meeting_row = verify.execute("SELECT id, channel_id, title FROM meetings WHERE id = 7").fetchone()
    verify.close()

    assert ch_row == (1, "Product", "product", None)
    assert meeting_row == (7, 1, "Existing Channel Meeting")
