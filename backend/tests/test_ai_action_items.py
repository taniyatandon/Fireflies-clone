import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import build_engine, init_db
from app.models.meeting import Participant, TranscriptSegment
from app.services.ai_insights_service import (
    AIInsightsService,
    LLMExtractedActionItem,
    LLMActionItemsPayload,
    validate_llm_action_items,
)


def _gemini_json_response(payload_dict: dict) -> dict:
    return {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": json.dumps(payload_dict)},
                    ]
                }
            }
        ]
    }


def _patch_httpx_for_gemini(
    monkeypatch: pytest.MonkeyPatch,
    handler,
    *,
    api_key: str = "test-gemini-key",
) -> None:
    monkeypatch.setenv("LLM_ENABLED", "true")
    monkeypatch.setenv("GEMINI_API_KEY", api_key)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    get_settings.cache_clear()

    real_client_cls = httpx.Client

    def mock_client_factory(*args, **kwargs):
        return real_client_cls(transport=httpx.MockTransport(handler))

    monkeypatch.setattr("app.services.llm.gemini_provider.httpx.Client", mock_client_factory)


def _sample_segments_and_participants() -> tuple[list[TranscriptSegment], list[Participant]]:
    participants = [
        Participant(id=1, meeting_id=1, name="Daniel Carter", email=None, role="guest"),
        Participant(id=2, meeting_id=1, name="Priya Shah", email=None, role="guest"),
        Participant(id=3, meeting_id=1, name="Alex Morgan", email=None, role="host"),
    ]
    segments = [
        TranscriptSegment(
            id=101,
            meeting_id=1,
            speaker_id=3,
            speaker_label="Alex Morgan",
            start_ms=0,
            end_ms=4000,
            text="Let's review this week's product performance.",
            position=0,
        ),
        TranscriptSegment(
            id=102,
            meeting_id=1,
            speaker_id=1,
            speaker_label="Daniel Carter",
            start_ms=4500,
            end_ms=10000,
            text="I'll investigate the email delivery delays by Friday.",
            position=1,
        ),
        TranscriptSegment(
            id=103,
            meeting_id=1,
            speaker_id=3,
            speaker_label="Alex Morgan",
            start_ms=10500,
            end_ms=16000,
            text="Priya, please prepare three onboarding improvement suggestions by Thursday.",
            position=2,
        ),
        TranscriptSegment(
            id=104,
            meeting_id=1,
            speaker_id=2,
            speaker_label="Priya Shah",
            start_ms=16500,
            end_ms=20000,
            text="Sounds good, I'll put those three onboarding suggestions together by Thursday.",
            position=3,
        ),
        TranscriptSegment(
            id=105,
            meeting_id=1,
            speaker_id=1,
            speaker_label="Daniel Carter",
            start_ms=20500,
            end_ms=25000,
            text="We could consider adding caching if traffic spikes.",
            position=4,
        ),
        TranscriptSegment(
            id=106,
            meeting_id=1,
            speaker_id=2,
            speaker_label="Priya Shah",
            start_ms=25500,
            end_ms=31000,
            text="Maybe someone could build an interactive product tour later.",
            position=5,
        ),
        TranscriptSegment(
            id=107,
            meeting_id=1,
            speaker_id=3,
            speaker_label="Alex Morgan",
            start_ms=31500,
            end_ms=37000,
            text="Somebody should write up the post-beta monitoring checklist eventually.",
            position=6,
        ),
    ]
    return segments, participants


def test_action_items_explicit_commitment_assignment_and_unassigned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    segments, participants = _sample_segments_and_participants()

    def ok_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_gemini_json_response(
                {
                    "action_items": [
                        {
                            "task": "Investigate email delivery delays",
                            "owner": "Daniel Carter",
                            "deadline_text": "Friday",
                            "due_date_iso": None,
                            "due_date_status": "tentative",
                            "commitment_status": "confirmed",
                            "evidence_quote": "I'll investigate the email delivery delays by Friday.",
                            "source_segment_positions": [1],
                        },
                        {
                            "task": "Prepare three onboarding improvement suggestions",
                            "owner": "Priya",
                            "deadline_text": "Thursday",
                            "due_date_iso": None,
                            "due_date_status": "confirmed",
                            "commitment_status": "confirmed",
                            "evidence_quote": "prepare three onboarding improvement suggestions by Thursday",
                            "source_segment_positions": [2, 3],
                        },
                        {
                            "task": "Write the post-beta monitoring checklist",
                            "owner": None,
                            "deadline_text": None,
                            "due_date_iso": None,
                            "due_date_status": None,
                            "commitment_status": "unresolved",
                            "evidence_quote": "write up the post-beta monitoring checklist eventually",
                            "source_segment_positions": [6],
                        },
                    ]
                }
            ),
        )

    _patch_httpx_for_gemini(monkeypatch, ok_handler)
    service = AIInsightsService()
    result = service.generate_action_items(segments, participants=participants)

    assert result.source == "llm"
    assert len(result.items) == 3

    first, second, third = result.items
    assert first.text == "Investigate email delivery delays"
    assert first.assignee_label == "Daniel Carter"
    assert first.assignee_id == 1
    assert first.due_date_text == "Friday"
    assert first.source_segment_id == 102
    assert first.source_start_ms == 4500

    # First-name alias ("Priya") resolved against meeting participants ("Priya Shah")
    assert second.text == "Prepare three onboarding improvement suggestions"
    assert second.assignee_label == "Priya Shah"
    assert second.assignee_id == 2
    assert second.due_date_text == "Thursday"
    assert second.source_segment_id == 103
    assert second.source_start_ms == 10500

    # Missing owner and missing deadline remain unassigned/None
    assert third.text == "Write the post-beta monitoring checklist"
    assert third.assignee_id is None
    assert third.assignee_label is None
    assert third.due_date_text is None
    assert third.due_date_status is None
    assert third.commitment_status == "unresolved"


def test_action_items_empty_result_from_llm_does_not_reintroduce_extractive_false_positives(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When LLM returns [] (no genuine tasks), deterministic extractive fallback must NOT inject false positives."""
    segments = [
        TranscriptSegment(
            id=201,
            meeting_id=1,
            speaker_id=1,
            speaker_label="Alex Morgan",
            start_ms=0,
            end_ms=4000,
            text="Let's review this week's product performance.",
            position=0,
        ),
        TranscriptSegment(
            id=202,
            meeting_id=1,
            speaker_id=2,
            speaker_label="Priya Shah",
            start_ms=4500,
            end_ms=9000,
            text="We should consider caching if traffic grows.",
            position=1,
        ),
        TranscriptSegment(
            id=203,
            meeting_id=1,
            speaker_id=1,
            speaker_label="Alex Morgan",
            start_ms=9500,
            end_ms=14000,
            text="Maybe we could try a quick product tour, or maybe not.",
            position=2,
        ),
    ]

    def empty_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_gemini_json_response({"action_items": []}))

    _patch_httpx_for_gemini(monkeypatch, empty_handler)
    service = AIInsightsService()
    result = service.generate_action_items(segments)

    assert result.source == "llm"
    assert result.items == []


def test_validate_llm_action_items_deduplicates_same_owner_near_duplicates_only() -> None:
    segments, participants = _sample_segments_and_participants()
    payload = LLMActionItemsPayload(
        action_items=[
            LLMExtractedActionItem(
                task="Prepare three onboarding improvement suggestions",
                owner="Priya Shah",
                deadline_text="Thursday",
                commitment_status="confirmed",
                evidence_quote="prepare three onboarding improvement suggestions by Thursday",
                source_segment_positions=[2],
            ),
            LLMExtractedActionItem(
                task="Prepare the three onboarding improvement suggestions",
                owner="Priya",
                deadline_text="Thursday",
                commitment_status="confirmed",
                evidence_quote="I'll put those three onboarding suggestions together by Thursday",
                source_segment_positions=[3],
            ),
            LLMExtractedActionItem(
                task="Investigate email delivery delays",
                owner="Daniel Carter",
                deadline_text="Friday",
                commitment_status="confirmed",
                evidence_quote="I'll investigate the email delivery delays by Friday.",
                source_segment_positions=[1],
            ),
            LLMExtractedActionItem(
                task="Profile database queries",
                owner="Daniel Carter",
                deadline_text=None,
                commitment_status="confirmed",
                evidence_quote="We could consider adding caching if traffic spikes.",
                source_segment_positions=[4],
            ),
        ]
    )

    validated = validate_llm_action_items(payload, segments, participants=participants)
    assert len(validated) == 3
    assert [item.text for item in validated] == [
        "Prepare three onboarding improvement suggestions",
        "Investigate email delivery delays",
        "Profile database queries",
    ]


@pytest.mark.parametrize(
    "bad_payload",
    [
        # Unsupported owner not present in transcript/participants
        {
            "action_items": [
                {
                    "task": "Investigate email delivery delays",
                    "owner": "Nonexistent Person",
                    "deadline_text": "Friday",
                    "commitment_status": "confirmed",
                    "evidence_quote": "I'll investigate the email delivery delays by Friday.",
                    "source_segment_positions": [1],
                }
            ]
        },
        # Hallucinated deadline not present in cited or adjacent segment
        {
            "action_items": [
                {
                    "task": "Investigate email delivery delays",
                    "owner": "Daniel Carter",
                    "deadline_text": "December 31, 2099",
                    "commitment_status": "confirmed",
                    "evidence_quote": "I'll investigate the email delivery delays by Friday.",
                    "source_segment_positions": [1],
                }
            ]
        },
        # Out-of-range segment citation
        {
            "action_items": [
                {
                    "task": "Investigate email delivery delays",
                    "owner": "Daniel Carter",
                    "deadline_text": "Friday",
                    "commitment_status": "confirmed",
                    "evidence_quote": "I'll investigate the email delivery delays by Friday.",
                    "source_segment_positions": [99],
                }
            ]
        },
        # Fabricated evidence quote
        {
            "action_items": [
                {
                    "task": "Deploy billing microservice to staging",
                    "owner": "Daniel Carter",
                    "deadline_text": None,
                    "commitment_status": "confirmed",
                    "evidence_quote": "Deploy billing microservice to staging immediately",
                    "source_segment_positions": [1],
                }
            ]
        },
    ],
)
def test_action_items_validation_rejects_hallucinations_and_falls_back(
    monkeypatch: pytest.MonkeyPatch,
    bad_payload: dict,
) -> None:
    segments, participants = _sample_segments_and_participants()

    def bad_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_gemini_json_response(bad_payload))

    _patch_httpx_for_gemini(monkeypatch, bad_handler)
    service = AIInsightsService()
    result = service.generate_action_items(segments, participants=participants)

    assert result.source == "extractive"
    assert isinstance(result.items, list)


def test_action_items_provider_error_falls_back_cleanly_on_create(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": {"message": "upstream overloaded"}})

    _patch_httpx_for_gemini(monkeypatch, failing_handler)

    res = client.post(
        "/api/meetings",
        json={
            "title": "Outage Fallback Test",
            "started_at": "2026-12-10T10:00:00Z",
            "channel_slug": "product",
            "source": "upload",
            "participants": ["Daniel Carter", "Priya Shah"],
            "transcript_format": "plaintext",
            "transcript": (
                "Daniel Carter: I will fix the export bug by Friday.\n"
                "Priya Shah: I'll test the fix afterwards.\n"
            ),
        },
    )
    assert res.status_code == 201
    detail = res.json()
    assert detail["summary"]["source"] == "extractive"
    assert len(detail["action_items"]) >= 1
    assert "upstream overloaded" not in json.dumps(detail).lower()


def test_action_items_persist_and_regeneration_preserves_user_edits_and_completed(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_phase = {"step": 1}

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        sys_inst = body["system_instruction"]["parts"][0]["text"]
        if "Summary (overview) and Key Points" in sys_inst:
            return httpx.Response(
                200,
                json=_gemini_json_response(
                    {
                        "overview": (
                            "Daniel Carter will investigate email delivery delays by Friday, and "
                            "Priya Shah will prepare onboarding suggestions by Thursday."
                        ),
                        "overview_evidence_positions": [1, 2],
                        "key_points": [
                            {"point": "Daniel Carter owns investigating email delivery delays by Friday.", "evidence_segment_positions": [1]},
                            {"point": "Priya Shah will prepare onboarding suggestions by Thursday.", "evidence_segment_positions": [2]},
                        ],
                    }
                ),
            )

        if call_phase["step"] == 1:
            return httpx.Response(
                200,
                json=_gemini_json_response(
                    {
                        "action_items": [
                            {
                                "task": "Investigate email delivery delays",
                                "owner": "Daniel Carter",
                                "deadline_text": "Friday",
                                "commitment_status": "confirmed",
                                "evidence_quote": "I will investigate email delivery delays by Friday.",
                                "source_segment_positions": [1],
                            },
                            {
                                "task": "Prepare onboarding suggestions",
                                "owner": "Priya Shah",
                                "deadline_text": "Thursday",
                                "commitment_status": "confirmed",
                                "evidence_quote": "Priya, please prepare onboarding suggestions by Thursday.",
                                "source_segment_positions": [2],
                            },
                            {
                                "task": "Prepare updated release plan",
                                "owner": "Alex Morgan",
                                "deadline_text": "Wednesday",
                                "commitment_status": "confirmed",
                                "evidence_quote": "I will prepare the updated release plan by Wednesday.",
                                "source_segment_positions": [3],
                            },
                        ]
                    }
                ),
            )

        # Phase step == 2 (regeneration returns refined release plan task + repeats edited/completed items)
        return httpx.Response(
            200,
            json=_gemini_json_response(
                {
                    "action_items": [
                        {
                            "task": "Investigate email delivery delays",
                            "owner": "Daniel Carter",
                            "deadline_text": "Friday",
                            "commitment_status": "confirmed",
                            "evidence_quote": "I will investigate email delivery delays by Friday.",
                            "source_segment_positions": [1],
                        },
                        {
                            "task": "Prepare onboarding suggestions",
                            "owner": "Priya Shah",
                            "deadline_text": "Thursday",
                            "commitment_status": "confirmed",
                            "evidence_quote": "Priya, please prepare onboarding suggestions by Thursday.",
                            "source_segment_positions": [2],
                        },
                        {
                            "task": "Draft updated rollout and release plan",
                            "owner": "Alex Morgan",
                            "deadline_text": "Wednesday",
                            "commitment_status": "confirmed",
                            "evidence_quote": "I will prepare the updated release plan by Wednesday.",
                            "source_segment_positions": [3],
                        },
                    ]
                }
            ),
        )

    _patch_httpx_for_gemini(monkeypatch, handler)

    create_res = client.post(
        "/api/meetings",
        json={
            "title": "Action Item Regeneration Persistence",
            "started_at": "2026-12-10T10:00:00Z",
            "channel_slug": "product",
            "source": "upload",
            "participants": ["Alex Morgan", "Daniel Carter", "Priya Shah"],
            "transcript_format": "plaintext",
            "transcript": (
                "Alex Morgan: Welcome to the weekly product sync.\n"
                "Daniel Carter: I will investigate email delivery delays by Friday.\n"
                "Alex Morgan: Priya, please prepare onboarding suggestions by Thursday.\n"
                "Alex Morgan: I will prepare the updated release plan by Wednesday.\n"
            ),
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    mid = created["id"]
    assert len(created["action_items"]) == 3

    by_text = {ai["text"]: ai for ai in created["action_items"]}
    daniel_id = by_text["Investigate email delivery delays"]["id"]
    priya_id = by_text["Prepare onboarding suggestions"]["id"]

    # User completes Daniel's task and edits Priya's task text; also adds a manual task.
    patch_done = client.patch(f"/api/action-items/{daniel_id}", json={"completed": True})
    assert patch_done.status_code == 200
    patch_text = client.patch(
        f"/api/action-items/{priya_id}",
        json={"text": "Priya: share 3 prioritized onboarding ideas"},
    )
    assert patch_text.status_code == 200

    manual_res = client.post(
        f"/api/meetings/{mid}/action-items",
        json={"text": "Manual follow-up added by reviewer", "assignee": "Alex Morgan"},
    )
    assert manual_res.status_code == 201
    manual_id = manual_res.json()["id"]

    topics_before = created["topics"]
    chapters_before = created["chapters"]

    call_phase["step"] = 2
    regen_res = client.post(f"/api/meetings/{mid}/regenerate")
    assert regen_res.status_code == 200

    refreshed = client.get(f"/api/meetings/{mid}").json()
    items = refreshed["action_items"]
    items_by_id = {item["id"]: item for item in items}

    # Completed, user-edited, and manually added tasks survived intact without duplication
    assert items_by_id[daniel_id]["completed"] is True
    assert items_by_id[priya_id]["text"] == "Priya: share 3 prioritized onboarding ideas"
    assert items_by_id[manual_id]["text"] == "Manual follow-up added by reviewer"

    texts = [item["text"] for item in items]
    # Daniel's completed item must not be duplicated by regeneration
    assert texts.count("Investigate email delivery delays") == 1
    # Priya's edited item (matched by source_segment_id) must not be duplicated by regeneration
    assert "Prepare onboarding suggestions" not in texts
    # Unedited open item from step 1 was cleanly updated to step 2 output
    assert "Draft updated rollout and release plan" in texts
    assert "Prepare updated release plan" not in texts
    assert len(items) == 4

    # Phase 3 must leave Topics and Chapters untouched
    assert refreshed["topics"] == topics_before
    assert refreshed["chapters"] == chapters_before


def test_legacy_sqlite_migration_adds_is_user_edited_without_losing_rows(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(120) NOT NULL,
            email VARCHAR(255) NOT NULL UNIQUE,
            avatar_url VARCHAR(500),
            role VARCHAR(64) NOT NULL DEFAULT 'Product Lead',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(80) NOT NULL UNIQUE,
            slug VARCHAR(80) NOT NULL UNIQUE,
            description TEXT,
            visibility VARCHAR(32) NOT NULL DEFAULT 'public'
        );
        CREATE TABLE meetings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title VARCHAR(255) NOT NULL,
            started_at DATETIME NOT NULL,
            duration_ms INTEGER NOT NULL DEFAULT 0,
            capture_source VARCHAR(32) NOT NULL DEFAULT 'upload',
            audio_url VARCHAR(500),
            channel_id INTEGER REFERENCES channels(id) ON DELETE SET NULL,
            owner_id INTEGER NOT NULL REFERENCES users(id),
            host_name VARCHAR(120),
            is_shared BOOLEAN NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE participants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
            name VARCHAR(120) NOT NULL,
            email VARCHAR(255),
            role VARCHAR(32) NOT NULL DEFAULT 'guest'
        );
        CREATE TABLE transcript_segments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
            speaker_id INTEGER REFERENCES participants(id) ON DELETE SET NULL,
            speaker_label VARCHAR(120) NOT NULL,
            start_ms INTEGER NOT NULL,
            end_ms INTEGER NOT NULL,
            text TEXT NOT NULL,
            position INTEGER NOT NULL
        );
        CREATE TABLE action_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
            text TEXT NOT NULL,
            assignee_id INTEGER REFERENCES participants(id) ON DELETE SET NULL,
            assignee_label VARCHAR(120),
            due_date VARCHAR(40),
            due_date_text VARCHAR(120),
            due_date_status VARCHAR(20),
            commitment_status VARCHAR(20),
            source_segment_id INTEGER REFERENCES transcript_segments(id) ON DELETE SET NULL,
            source_start_ms INTEGER,
            completed BOOLEAN NOT NULL DEFAULT 0,
            position INTEGER NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO users (id, name, email) VALUES (1, 'Alex Morgan', 'alex@example.com');
        INSERT INTO meetings (id, title, started_at, owner_id) VALUES (1, 'Legacy Meeting', '2026-12-01T10:00:00', 1);
        INSERT INTO action_items (id, meeting_id, text, completed, position) VALUES (1, 1, 'Legacy preserved task', 0, 0);
        """
    )
    conn.commit()
    conn.close()

    engine, _ = build_engine(f"sqlite:///{db_path}")
    init_db(engine)

    with Session(engine) as session:
        cols = {row[1] for row in session.execute(text("PRAGMA table_info(action_items)")).fetchall()}
        assert "is_user_edited" in cols
        row = session.execute(text("SELECT text, is_user_edited FROM action_items WHERE id = 1")).fetchone()
        assert row is not None
        assert row[0] == "Legacy preserved task"
        assert row[1] == 0

    engine.dispose()
