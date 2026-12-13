import json
from pathlib import Path
import sqlite3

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
    LLMDiscussionChapter,
    LLMStructuredNotes,
    LLMTopicEntry,
    LLMTopicsChaptersNotesPayload,
    validate_topics_chapters_and_notes,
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


def _sample_product_meeting() -> tuple[list[TranscriptSegment], list[Participant]]:
    participants = [
        Participant(id=1, meeting_id=1, name="Sarah Miller", email=None, role="host"),
        Participant(id=2, meeting_id=1, name="Alex Morgan", email=None, role="guest"),
        Participant(id=3, meeting_id=1, name="Priya Shah", email=None, role="guest"),
        Participant(id=4, meeting_id=1, name="Daniel Carter", email=None, role="guest"),
    ]
    turns = [
        ("Sarah Miller", 0, 8000, "Good morning, everyone. Let's review product onboarding and dashboard latency."),
        ("Alex Morgan", 8000, 16000, "Registrations increased by 20%, but onboarding completion dropped from 65% to 58%."),
        ("Priya Shah", 16000, 24000, "Support tickets show email verification emails are delayed. Let's simplify instructions rather than removing verification."),
        ("Daniel Carter", 24000, 32000, "Agreed on keeping verification. I'll investigate email delivery delays by Friday."),
        ("Alex Morgan", 32000, 40000, "On dashboard performance, pages take five seconds to load."),
        ("Priya Shah", 40000, 48000, "We could consider caching, though we have not confirmed the bottleneck yet."),
        ("Sarah Miller", 48000, 56000, "Should we approve a giveaway or product tour today? No decision yet—let's revisit after user feedback."),
        ("Sarah Miller", 56000, 64000, "Thanks, everyone. Meeting adjourned."),
    ]
    segments = [
        TranscriptSegment(
            id=100 + idx,
            meeting_id=1,
            speaker_id=None,
            speaker_label=spk,
            start_ms=start_ms,
            end_ms=end_ms,
            text=txt,
            position=idx,
        )
        for idx, (spk, start_ms, end_ms, txt) in enumerate(turns)
    ]
    return segments, participants


def test_phase4_topic_dedup_generic_rejection_and_closing_remark_merge() -> None:
    segments, participants = _sample_product_meeting()
    payload = LLMTopicsChaptersNotesPayload(
        topics=[
            LLMTopicEntry(label="Prepare", evidence_segment_positions=[0]),
            LLMTopicEntry(label="Discussion", evidence_segment_positions=[0]),
            LLMTopicEntry(label="Improve Review", evidence_segment_positions=[1]),
            LLMTopicEntry(label="Onboarding Completion Issues", evidence_segment_positions=[1]),
            LLMTopicEntry(label="Onboarding Completion", evidence_segment_positions=[1]),
            LLMTopicEntry(label="Email Verification Experience", evidence_segment_positions=[2, 3]),
            LLMTopicEntry(label="Dashboard Performance", evidence_segment_positions=[4, 5]),
        ],
        chapters=[
            LLMDiscussionChapter(
                title="Onboarding Metrics and Email Verification",
                description="Reviewed 20% registration growth, 58% completion drop, and confirmed keeping email verification.",
                start_segment_pos=0,
                end_segment_pos=3,
            ),
            LLMDiscussionChapter(
                title="Dashboard Latency and Pending Feature Decisions",
                description="Discussed 5-second dashboard loading, unapproved caching suggestion, and deferred product tour.",
                start_segment_pos=4,
                end_segment_pos=6,
            ),
            LLMDiscussionChapter(
                title="Closing",
                description="Thanks and meeting adjournment.",
                start_segment_pos=7,
                end_segment_pos=7,
            ),
        ],
        notes=LLMStructuredNotes(
            meeting_purpose="Review weekly registration growth, onboarding completion bottlenecks, and dashboard load latency.",
            discussion_highlights=[
                "Team prioritized simplifying verification instructions without disabling verification security checks.",
            ],
            key_findings_and_metrics=[
                "Registrations grew 20% while onboarding completion dropped from 65% to 58%.",
                "Dashboard pages take roughly 5 seconds to load.",
            ],
            decisions_made=[
                "Keep email verification enabled for account security.",
            ],
            open_questions_and_unresolved=[
                "Dashboard caching remains an unapproved suggestion until bottlenecks are profiled.",
                "Giveaway and product tour proposals remain undecided pending user feedback.",
            ],
            risks_and_blockers=[
                "Delayed verification emails and unclear instructions hurt onboarding completion.",
            ],
            evidence_segment_positions=[1, 2, 3, 4, 5, 6],
        ),
    )

    topics, chapters, notes = validate_topics_chapters_and_notes(
        payload,
        segments,
        participants=participants,
        meeting_title="Weekly Product Performance Review",
    )

    # Generic words ('prepare', 'discussion', 'improve review') and duplicate ('onboarding completion') excluded
    assert topics == [
        "onboarding completion issues",
        "email verification experience",
        "dashboard performance",
    ]

    # Standalone 1-turn closing chapter was merged cleanly into penultimate chapter
    assert len(chapters) == 2
    assert chapters[0].start_ms == 0
    assert chapters[0].end_ms == 32000
    assert chapters[1].start_ms == 32000
    assert chapters[1].end_ms == 64000
    assert chapters[0].position == 0
    assert chapters[1].position == 1

    # Structured notes headings, metrics, decision vs unapproved distinction preserved
    assert "Meeting purpose:" in notes
    assert "Key findings and metrics:" in notes
    assert "Decisions made:" in notes
    assert "Open questions and unresolved issues:" in notes
    assert "Risks and blockers:" in notes
    assert "unapproved suggestion" in notes


def test_phase4_validation_rejects_generic_only_topics_bad_chapters_and_hallucinations() -> None:
    segments, participants = _sample_product_meeting()

    def run_payload(payload_dict: dict):
        def _handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=_gemini_json_response(payload_dict))

        _patch = httpx.Client(transport=httpx.MockTransport(_handler))
        from app.services.llm import GeminiProvider, LLMRouter

        provider = GeminiProvider(api_key="test-key", client=_patch)
        svc = AIInsightsService(router=LLMRouter([provider], max_retries=0, enabled=True))
        return svc.generate_topics_chapters_and_notes(
            segments,
            participants=participants,
            meeting_title="Weekly Product Performance Review",
        )

    # 1. Generic-only topics rejected -> safe deterministic fallback
    res_generic = run_payload(
        {
            "topics": [
                {"label": "Discussion", "evidence_segment_positions": [0]},
                {"label": "Prepare", "evidence_segment_positions": [1]},
            ],
            "chapters": [
                {
                    "title": "Product Onboarding Review",
                    "description": "Reviewed metrics across onboarding and dashboard speed.",
                    "start_segment_pos": 0,
                    "end_segment_pos": 7,
                }
            ],
            "notes": {
                "meeting_purpose": "Review weekly onboarding metrics and dashboard speed.",
                "discussion_highlights": ["Reviewed completion metrics across the funnel."],
                "key_findings_and_metrics": [],
                "decisions_made": [],
                "open_questions_and_unresolved": [],
                "risks_and_blockers": [],
                "evidence_segment_positions": [0, 1],
            },
        }
    )
    assert res_generic.source == "extractive"

    # 2. Out-of-order / overlapping chapters rejected -> deterministic fallback
    res_overlap = run_payload(
        {
            "topics": [
                {"label": "Onboarding Completion Issues", "evidence_segment_positions": [1]},
            ],
            "chapters": [
                {
                    "title": "Dashboard Performance",
                    "description": "Discussed slow five-second dashboard performance.",
                    "start_segment_pos": 4,
                    "end_segment_pos": 7,
                },
                {
                    "title": "Onboarding Dropoff",
                    "description": "Reviewed 58% completion rate drop.",
                    "start_segment_pos": 0,
                    "end_segment_pos": 5,
                },
            ],
            "notes": {
                "meeting_purpose": "Review weekly onboarding metrics.",
                "discussion_highlights": ["Reviewed completion drop."],
                "key_findings_and_metrics": [],
                "decisions_made": [],
                "open_questions_and_unresolved": [],
                "risks_and_blockers": [],
                "evidence_segment_positions": [1],
            },
        }
    )
    assert res_overlap.source == "extractive"

    # 3. Unsupported metric/name in notes rejected -> deterministic fallback
    res_hallucinated = run_payload(
        {
            "topics": [
                {"label": "Dashboard Performance", "evidence_segment_positions": [4]},
            ],
            "chapters": [
                {
                    "title": "Onboarding and Latency Review",
                    "description": "Reviewed onboarding completion and dashboard loading latency.",
                    "start_segment_pos": 0,
                    "end_segment_pos": 7,
                }
            ],
            "notes": {
                "meeting_purpose": "Review metrics with Jonathan Mercer across regions.",
                "discussion_highlights": ["Latency jumped to 99% error rate."],
                "key_findings_and_metrics": [],
                "decisions_made": [],
                "open_questions_and_unresolved": [],
                "risks_and_blockers": [],
                "evidence_segment_positions": [4],
            },
        }
    )
    assert res_hallucinated.source == "extractive"


def test_phase4_long_transcript_chunking_preserves_global_positions_and_timestamps() -> None:
    participants = [Participant(id=1, meeting_id=1, name="Maya Lin", role="host", avatar_color="#6E49F2")]
    long_text = "Onboarding completion rate dropped to 58% and dashboard loading takes 5 seconds. " * 12
    segments = [
        TranscriptSegment(
            id=i + 1,
            meeting_id=1,
            speaker_id=1,
            speaker_label="Maya Lin",
            start_ms=i * 10000,
            end_ms=(i + 1) * 10000,
            text=long_text,
            position=i,
        )
        for i in range(40)
    ]

    calls = 0

    def chunk_handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        body_str = req.content.decode("utf-8")
        if "Consolidate the following" in body_str:
            return httpx.Response(
                200,
                json=_gemini_json_response(
                    {
                        "topics": [
                            {"label": "Onboarding Completion Issues", "evidence_segment_positions": [0]},
                            {"label": "Dashboard Performance", "evidence_segment_positions": [39]},
                        ],
                        "notes": {
                            "meeting_purpose": "Analyze 58% onboarding completion rate and 5-second dashboard loading latency.",
                            "discussion_highlights": ["Synthesized metrics across early and late review segments."],
                            "key_findings_and_metrics": ["Onboarding completion stands at 58% and dashboard load time is 5 seconds."],
                            "decisions_made": [],
                            "open_questions_and_unresolved": [],
                            "risks_and_blockers": ["Elevated 5-second dashboard latency persists."],
                            "evidence_segment_positions": [0, 39],
                        },
                    }
                ),
            )
        # Inspect part bounds in prompt to return global chapter positions matching the chunk
        import re as _re

        match = _re.search(r"valid segment positions (\d+)\.\.(\d+)", body_str)
        assert match is not None
        c_start, c_end = int(match.group(1)), int(match.group(2))
        return httpx.Response(
            200,
            json=_gemini_json_response(
                {
                    "topics": [
                        {"label": "Dashboard Performance", "evidence_segment_positions": [c_start]},
                    ],
                    "chapters": [
                        {
                            "title": "Onboarding and Dashboard Performance Overview",
                            "description": "Reviewed 58% onboarding completion rate and 5-second dashboard load time.",
                            "start_segment_pos": c_start,
                            "end_segment_pos": c_end,
                        }
                    ],
                    "notes": {
                        "meeting_purpose": "Review onboarding completion metrics.",
                        "discussion_highlights": ["Reviewed onboarding completion and dashboard latency."],
                        "key_findings_and_metrics": ["58% onboarding completion and 5 seconds load time."],
                        "decisions_made": [],
                        "open_questions_and_unresolved": [],
                        "risks_and_blockers": [],
                        "evidence_segment_positions": [c_start],
                    },
                }
            ),
        )

    from app.services.llm import GeminiProvider, LLMRouter

    provider = GeminiProvider(
        api_key="test-key",
        client=httpx.Client(transport=httpx.MockTransport(chunk_handler)),
    )
    svc = AIInsightsService(router=LLMRouter([provider], max_retries=0, enabled=True))
    res = svc.generate_topics_chapters_and_notes(segments, participants=participants, meeting_title="Long Review")

    assert res.source == "llm"
    assert calls >= 3  # chunk calls + consolidation call
    assert res.topics == ["onboarding completion issues", "dashboard performance"]
    assert len(res.chapters) >= 2
    assert res.chapters[0].start_ms == 0
    assert res.chapters[-1].end_ms == 400_000
    assert all(res.chapters[i].end_ms <= res.chapters[i + 1].start_ms for i in range(len(res.chapters) - 1))


def test_phase4_create_upload_persist_and_regeneration_data_safety(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mode = {"fail_phase4": False, "fail_all": False}

    def smart_handler(req: httpx.Request) -> httpx.Response:
        if mode["fail_all"]:
            return httpx.Response(503, json={"error": {"message": "provider unavailable"}})

        body = json.loads(req.content.decode("utf-8"))
        sys_inst = body["system_instruction"]["parts"][0]["text"]

        if "grounded JSON overview and key points" in sys_inst:
            return httpx.Response(
                200,
                json=_gemini_json_response(
                    {
                        "overview": (
                            "Sarah Miller, Alex Morgan, and Priya Shah reviewed 15% traffic growth and 3.2% conversion. "
                            "Priya will review the landing page by Thursday and mobile usability by Wednesday."
                        ),
                        "overview_evidence_positions": [0, 1, 2],
                        "key_points": [
                            {"point": "Website traffic rose 15% while conversion stayed at 3.2%.", "evidence_segment_positions": [0]},
                            {"point": "Priya Shah owns landing page recommendations by Thursday and mobile review by Wednesday.", "evidence_segment_positions": [1, 2]},
                        ],
                    }
                ),
            )

        if "action-item extractor" in sys_inst:
            return httpx.Response(
                200,
                json=_gemini_json_response(
                    {
                        "action_items": [
                            {
                                "task": "Review landing page and identify conversion improvements",
                                "owner": "Priya Shah",
                                "deadline_text": "Thursday",
                                "commitment_status": "confirmed",
                                "evidence_quote": "review the landing page by Thursday",
                                "source_segment_positions": [1],
                            },
                            {
                                "task": "Complete mobile landing page review",
                                "owner": "Priya Shah",
                                "deadline_text": "Wednesday",
                                "commitment_status": "confirmed",
                                "evidence_quote": "test the mobile landing page by Wednesday",
                                "source_segment_positions": [2],
                            },
                        ]
                    }
                ),
            )

        # Phase 4 handler
        if mode["fail_phase4"]:
            return httpx.Response(503, json={"error": {"message": "temporary phase4 failure"}})

        return httpx.Response(
            200,
            json=_gemini_json_response(
                {
                    "topics": [
                        {"label": "Landing Page Conversion Optimization", "evidence_segment_positions": [0, 1]},
                        {"label": "Mobile Landing Page Usability", "evidence_segment_positions": [2]},
                        {"label": "Social Media Giveaway Proposal", "evidence_segment_positions": [3]},
                    ],
                    "chapters": [
                        {
                            "title": "Campaign Conversion Metrics and Landing Page Review",
                            "description": "Reviewed 15% traffic increase and 3.2% conversion rate; Priya took landing page review.",
                            "start_segment_pos": 0,
                            "end_segment_pos": 1,
                        },
                        {
                            "title": "Mobile Usability and Deferred Giveaway Proposal",
                            "description": "Assigned Wednesday mobile usability test and deferred the social giveaway without approval.",
                            "start_segment_pos": 2,
                            "end_segment_pos": 3,
                        },
                    ],
                    "notes": {
                        "meeting_purpose": "Align on Q1 marketing campaign priorities, conversion metrics, and owner assignments.",
                        "discussion_highlights": [
                            "Landing page UX and mobile signup flow are top conversion levers.",
                        ],
                        "key_findings_and_metrics": [
                            "Traffic rose 15% last quarter while conversion rates stayed flat at 3.2%.",
                        ],
                        "decisions_made": [
                            "Prioritize landing page and mobile signup flow reviews first.",
                        ],
                        "open_questions_and_unresolved": [
                            "Social media giveaway remains unapproved and deferred to the next meeting.",
                        ],
                        "risks_and_blockers": [
                            "Mobile users struggle to locate the signup button.",
                        ],
                        "evidence_segment_positions": [0, 1, 2, 3],
                    },
                }
            ),
        )

    _patch_httpx_for_gemini(monkeypatch, smart_handler)

    transcript = (
        "Alex Morgan: Website traffic increased by 15%, but conversion rates remained at 3.2%.\n"
        "Priya Shah: I'll review the landing page by Thursday to improve conversions.\n"
        "Sarah Miller: Priya, please also test the mobile landing page by Wednesday since users cannot find the signup button.\n"
        "Alex Morgan: We should also consider a social media giveaway. Sarah Miller: Let's defer the giveaway—it is not approved today.\n"
    )
    create_res = client.post(
        "/api/meetings",
        json={
            "title": "Marketing Campaign Planning",
            "channel_slug": "product",
            "source": "upload",
            "participants": ["Sarah Miller", "Alex Morgan", "Priya Shah"],
            "transcript_format": "plaintext",
            "transcript": transcript,
        },
    )
    assert create_res.status_code == 201, create_res.text
    detail = create_res.json()
    mid = detail["id"]

    # Phase 4 persisted values verified through API and GET refresh
    assert detail["summary"]["source"] == "llm"
    assert detail["topics"] == [
        "Landing Page Conversion Optimization",
        "Mobile Landing Page Usability",
        "Social Media Giveaway Proposal",
    ]
    assert len(detail["chapters"]) == 2
    assert detail["chapters"][0]["start_ms"] == 0
    assert detail["chapters"][0]["end_ms"] == 16000
    assert detail["chapters"][1]["start_ms"] == 16000
    assert detail["chapters"][1]["end_ms"] == 32000
    assert "Meeting purpose:" in detail["summary"]["notes"]
    assert "Decisions made:" in detail["summary"]["notes"]
    assert "Open questions and unresolved issues:" in detail["summary"]["notes"]

    # Mark one task completed and edit another task text
    ai0, ai1 = detail["action_items"]
    client.patch(f"/api/action-items/{ai0['id']}", json={"completed": True})
    client.patch(f"/api/action-items/{ai1['id']}", json={"text": "Custom edited mobile task"})
    before_fail = client.get(f"/api/meetings/{mid}").json()

    # 1. Provider outage during regeneration MUST NOT overwrite valid LLM summary, topics, chapters, notes, or action items
    mode["fail_all"] = True
    regen_fail_res = client.post(f"/api/meetings/{mid}/regenerate")
    assert regen_fail_res.status_code == 200
    after_total_fail = client.get(f"/api/meetings/{mid}").json()
    assert after_total_fail["summary"]["overview"] == before_fail["summary"]["overview"]
    assert after_total_fail["summary"]["notes"] == before_fail["summary"]["notes"]
    assert after_total_fail["summary"]["source"] == "llm"
    assert after_total_fail["key_points"] == before_fail["key_points"]
    assert after_total_fail["topics"] == before_fail["topics"]
    assert after_total_fail["chapters"] == before_fail["chapters"]
    assert after_total_fail["action_items"] == before_fail["action_items"]

    # 2. Partial Phase 4 failure preserves existing Phase 4 topics/chapters/notes as well as Phase 2/3 data
    mode["fail_all"] = False
    mode["fail_phase4"] = True
    partial_res = client.post(f"/api/meetings/{mid}/regenerate")
    assert partial_res.status_code == 200
    after_partial = client.get(f"/api/meetings/{mid}").json()
    assert after_partial["topics"] == before_fail["topics"]
    assert after_partial["chapters"] == before_fail["chapters"]
    assert after_partial["summary"]["notes"] == before_fail["summary"]["notes"]
    assert after_partial["action_items"] == before_fail["action_items"]

    # Topic search/filtering still resolves using normalized lowercase Topic.label
    topic_res = client.get("/api/meetings", params={"topic": "Mobile Landing Page Usability"})
    assert topic_res.status_code == 200
    assert any(m["id"] == mid for m in topic_res.json())


def test_legacy_sqlite_migration_adds_chapter_end_ms_without_losing_rows(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_chapters.db"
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
        CREATE TABLE chapters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
            title VARCHAR(255) NOT NULL,
            start_ms INTEGER NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            position INTEGER NOT NULL
        );
        INSERT INTO users (id, name, email) VALUES (1, 'Alex Morgan', 'alex@example.com');
        INSERT INTO meetings (id, title, started_at, owner_id) VALUES (1, 'Legacy Chapters', '2026-12-01T10:00:00', 1);
        INSERT INTO chapters (id, meeting_id, title, start_ms, body, position) VALUES (1, 1, 'Opening Context', 0, 'Discussed Q1 goals.', 0);
        """
    )
    conn.commit()
    conn.close()

    engine, _ = build_engine(f"sqlite:///{db_path}")
    init_db(engine)

    with Session(engine) as session:
        cols = {row[1] for row in session.execute(text("PRAGMA table_info(chapters)")).fetchall()}
        assert "end_ms" in cols
        row = session.execute(text("SELECT title, start_ms, end_ms FROM chapters WHERE id = 1")).fetchone()
        assert row is not None
        assert row[0] == "Opening Context"
        assert row[1] == 0
        assert row[2] is None

    engine.dispose()



def test_phase4_notes_reclassifies_proposed_followup_out_of_decisions_made() -> None:
    participants = [
        Participant(id=1, meeting_id=1, name="Sarah Miller", email=None, role="host"),
        Participant(id=2, meeting_id=1, name="Alex Morgan", email=None, role="guest"),
        Participant(id=3, meeting_id=1, name="Priya Shah", email=None, role="guest"),
        Participant(id=4, meeting_id=1, name="Daniel Carter", email=None, role="guest"),
    ]
    turns = [
        ("Sarah Miller", 0, 8000, "Priya, please share landing page recommendations by Thursday and test mobile by Wednesday."),
        ("Priya Shah", 8000, 16000, "I'll share landing page recommendations by Thursday and complete mobile review by Wednesday."),
        ("Daniel Carter", 16000, 24000, "I'll share five alternative email subject lines by Friday."),
        ("Alex Morgan", 24000, 32000, "I'll send the dashboard metrics list by Monday."),
        ("Sarah Miller", 32000, 40000, "We have four confirmed tasks. Let's review everyone's progress next Tuesday."),
        ("Priya Shah", 40000, 48000, "Sounds good."),
    ]
    segments = [
        TranscriptSegment(
            id=500 + idx,
            meeting_id=1,
            speaker_id=None,
            speaker_label=spk,
            start_ms=s,
            end_ms=e,
            text=txt,
            position=idx,
        )
        for idx, (spk, s, e, txt) in enumerate(turns)
    ]

    payload = LLMTopicsChaptersNotesPayload(
        topics=[
            LLMTopicEntry(label="Landing Page Optimization", evidence_segment_positions=[0, 1]),
            LLMTopicEntry(label="Email Campaign Strategy", evidence_segment_positions=[2]),
            LLMTopicEntry(label="Analytics Dashboard Metrics", evidence_segment_positions=[3]),
        ],
        chapters=[
            LLMDiscussionChapter(
                title="Confirmed Tasks and Follow-up Plan",
                description="Assigned four confirmed marketing deliverables and proposed reviewing progress next Tuesday.",
                start_segment_pos=0,
                end_segment_pos=5,
            )
        ],
        notes=LLMStructuredNotes(
            meeting_purpose="Confirm marketing campaign deliverables and timelines.",
            discussion_highlights=["Reviewed four marketing campaign deliverables across team members."],
            key_findings_and_metrics=[],
            decisions_made=[
                "Priya will review the landing page by Thursday and test mobile usability by Wednesday.",
                "Daniel will share five email subject lines by Friday.",
                "Alex will send the dashboard metrics list by Monday.",
                "The next progress review meeting is scheduled for next Tuesday.",
            ],
            open_questions_and_unresolved=[],
            risks_and_blockers=[],
            evidence_segment_positions=[0, 1, 2, 3, 4],
        ),
    )

    _, _, formatted = validate_topics_chapters_and_notes(
        payload,
        segments,
        participants=participants,
        meeting_title="Marketing Campaign Planning",
    )

    assert "Decisions made:" in formatted
    decisions_block = formatted.split("Decisions made:\n", 1)[1]
    assert "Priya will review the landing page" in decisions_block
    assert "Daniel will share five email subject lines" in decisions_block
    assert "Alex will send the dashboard metrics list" in decisions_block
    assert "progress review" not in decisions_block.lower()

    highlights_block = formatted.split("Discussion highlights:\n", 1)[1].split("Decisions made:", 1)[0]
    assert "progress review meeting was proposed for next Tuesday" in highlights_block
    assert "is scheduled for" not in formatted.lower()


def test_phase4_regeneration_preserves_phase2_when_phase2_fails_and_phase4_succeeds(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    phase = {"step": 1}

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        sys_inst = body["system_instruction"]["parts"][0]["text"]

        if "grounded JSON overview and key points" in sys_inst:
            if phase["step"] == 2:
                return httpx.Response(503, json={"error": {"message": "summary unavailable"}})
            return httpx.Response(
                200,
                json=_gemini_json_response(
                    {
                        "overview": "Sarah Miller and Alex Morgan reviewed 15% traffic growth and 3.2% conversion.",
                        "overview_evidence_positions": [0],
                        "key_points": [
                            {"point": "Website traffic rose 15% while conversion remained 3.2%.", "evidence_segment_positions": [0]},
                        ],
                    }
                ),
            )

        if "action-item extractor" in sys_inst:
            return httpx.Response(200, json=_gemini_json_response({"action_items": []}))

        if phase["step"] == 1:
            return httpx.Response(
                200,
                json=_gemini_json_response(
                    {
                        "topics": [{"label": "Campaign Traffic Growth", "evidence_segment_positions": [0]}],
                        "chapters": [
                            {
                                "title": "Initial Campaign Review",
                                "description": "Discussed 15% traffic increase and 3.2% conversion.",
                                "start_segment_pos": 0,
                                "end_segment_pos": 1,
                            }
                        ],
                        "notes": {
                            "meeting_purpose": "Initial purpose from step 1.",
                            "discussion_highlights": ["Reviewed 15% traffic growth."],
                            "key_findings_and_metrics": ["Traffic rose 15%."],
                            "decisions_made": [],
                            "open_questions_and_unresolved": [],
                            "risks_and_blockers": [],
                            "evidence_segment_positions": [0],
                        },
                    }
                ),
            )

        return httpx.Response(
            200,
            json=_gemini_json_response(
                {
                    "topics": [{"label": "Landing Page Conversion Optimization", "evidence_segment_positions": [0, 1]}],
                    "chapters": [
                        {
                            "title": "Updated Conversion Optimization Review",
                            "description": "Updated focus on improving the 3.2% conversion rate.",
                            "start_segment_pos": 0,
                            "end_segment_pos": 1,
                        }
                    ],
                    "notes": {
                        "meeting_purpose": "Updated purpose focusing on conversion rate optimization.",
                        "discussion_highlights": ["Conversion rates remained at 3.2% despite 15% traffic growth."],
                        "key_findings_and_metrics": ["Conversion rate flat at 3.2%."],
                        "decisions_made": ["Priya Shah will review landing page recommendations by Thursday."],
                        "open_questions_and_unresolved": [],
                        "risks_and_blockers": [],
                        "evidence_segment_positions": [0, 1],
                    },
                }
            ),
        )

    _patch_httpx_for_gemini(monkeypatch, handler)
    create_res = client.post(
        "/api/meetings",
        json={
            "title": "Phase 2 Partial Fail Check",
            "channel_slug": "product",
            "source": "upload",
            "participants": ["Sarah Miller", "Alex Morgan", "Priya Shah"],
            "transcript_format": "plaintext",
            "transcript": (
                "Alex Morgan: Website traffic increased by 15%, while conversion stayed at 3.2%.\n"
                "Priya Shah: I will share three landing page recommendations by Thursday.\n"
            ),
        },
    )
    assert create_res.status_code == 201
    initial = create_res.json()
    mid = initial["id"]
    assert initial["summary"]["source"] == "llm"

    phase["step"] = 2
    regen = client.post(f"/api/meetings/{mid}/regenerate")
    assert regen.status_code == 200
    after = client.get(f"/api/meetings/{mid}").json()

    # Phase 2 summary & key points stayed intact despite Phase 2 outage
    assert after["summary"]["source"] == "llm"
    assert after["summary"]["overview"] == initial["summary"]["overview"]
    assert after["key_points"] == initial["key_points"]
    # Phase 4 succeeded and updated topics, chapters, and notes
    assert after["topics"] == ["Landing Page Conversion Optimization"]
    assert after["chapters"][0]["title"] == "Updated Conversion Optimization Review"
    assert "Updated purpose focusing on conversion rate optimization." in after["summary"]["notes"]


def test_phase4_legacy_chapter_serializes_null_end_ms_through_api(client: TestClient) -> None:
    meetings = client.get("/api/meetings").json()
    curated = next(m for m in meetings if m["title"] == "Q1 roadmap review")
    detail_res = client.get(f"/api/meetings/{curated['id']}")
    assert detail_res.status_code == 200
    chapters = detail_res.json()["chapters"]
    assert len(chapters) >= 1
    assert all("end_ms" in ch and ch["end_ms"] is None for ch in chapters)
    assert all(isinstance(ch["start_ms"], int) and ch["start_ms"] >= 0 for ch in chapters)


def test_phase4_mixed_provenance_preserves_llm_action_items_when_phase3_fails(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mode = {"fail_phase2": True, "fail_phase3": False}

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        sys_inst = body["system_instruction"]["parts"][0]["text"]

        if "grounded JSON overview and key points" in sys_inst:
            if mode["fail_phase2"]:
                return httpx.Response(503, json={"error": {"message": "phase2 outage"}})
            return httpx.Response(
                200,
                json=_gemini_json_response(
                    {
                        "overview": "Alex Morgan and Priya Shah aligned on Q1 release readiness and metrics.",
                        "overview_evidence_positions": [0, 1],
                        "key_points": [
                            {"point": "Priya Shah owns landing page recommendations by Thursday.", "evidence_segment_positions": [0]},
                        ],
                    }
                ),
            )

        if "action-item extractor" in sys_inst:
            if mode["fail_phase3"]:
                return httpx.Response(503, json={"error": {"message": "phase3 outage"}})
            return httpx.Response(
                200,
                json=_gemini_json_response(
                    {
                        "action_items": [
                            {
                                "task": "Review landing page conversion funnel",
                                "owner": "Priya Shah",
                                "deadline_text": "Thursday",
                                "commitment_status": "confirmed",
                                "evidence_quote": "review landing page conversions by Thursday",
                                "source_segment_positions": [0],
                            },
                            {
                                "task": "Prepare metrics list for dashboard",
                                "owner": "Alex Morgan",
                                "deadline_text": "Monday",
                                "commitment_status": "confirmed",
                                "evidence_quote": "prepare the dashboard metrics list by Monday",
                                "source_segment_positions": [1],
                            },
                        ]
                    }
                ),
            )

        return httpx.Response(
            200,
            json=_gemini_json_response(
                {
                    "topics": [{"label": "Landing Page Conversions", "evidence_segment_positions": [0, 1]}],
                    "chapters": [
                        {
                            "title": "Landing Page and Dashboard Metrics",
                            "description": "Priya and Alex aligned on conversion review and metrics list.",
                            "start_segment_pos": 0,
                            "end_segment_pos": 2,
                        }
                    ],
                    "notes": {
                        "meeting_purpose": "Align on conversion review and metrics tracking.",
                        "discussion_highlights": ["Assigned conversion review and dashboard metrics tracking."],
                        "key_findings_and_metrics": [],
                        "decisions_made": ["Priya owns landing page review; Alex owns dashboard metrics."],
                        "open_questions_and_unresolved": ["We could consider caching later."],
                        "risks_and_blockers": [],
                        "evidence_segment_positions": [0, 1, 2],
                    },
                }
            ),
        )

    _patch_httpx_for_gemini(monkeypatch, handler)
    create_res = client.post(
        "/api/meetings",
        json={
            "title": "Mixed Provenance Guard Test",
            "channel_slug": "product",
            "source": "upload",
            "participants": ["Priya Shah", "Alex Morgan"],
            "transcript_format": "plaintext",
            "transcript": (
                "Priya Shah: I'll review landing page conversions by Thursday.\n"
                "Alex Morgan: I'll prepare the dashboard metrics list by Monday.\n"
                "Alex Morgan: We should also review caching in our next meeting.\n"
            ),
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    mid = created["id"]
    # Initial Phase 2 failed (summary.source='extractive'), while Phase 3 succeeded with exact LLM items!
    assert created["summary"]["source"] == "extractive"
    assert [ai["text"] for ai in created["action_items"]] == [
        "Review landing page conversion funnel",
        "Prepare metrics list for dashboard",
    ]

    # Now trigger regeneration where Phase 3 fails: unedited LLM action items MUST remain preserved!
    mode["fail_phase2"] = False
    mode["fail_phase3"] = True
    regen_res = client.post(f"/api/meetings/{mid}/regenerate")
    assert regen_res.status_code == 200
    after = client.get(f"/api/meetings/{mid}").json()
    assert after["action_items"] == created["action_items"]


def test_phase4_regeneration_mid_transaction_write_failure_rolls_back_all_sections(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def ok_handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        sys_inst = body["system_instruction"]["parts"][0]["text"]
        if "grounded JSON overview and key points" in sys_inst:
            return httpx.Response(
                200,
                json=_gemini_json_response(
                    {
                        "overview": "Alex Morgan will ship the checklist by Friday.",
                        "overview_evidence_positions": [0],
                        "key_points": [
                            {"point": "Alex Morgan committed to shipping the checklist by Friday.", "evidence_segment_positions": [0]},
                        ],
                    }
                ),
            )
        if "action-item extractor" in sys_inst:
            return httpx.Response(
                200,
                json=_gemini_json_response(
                    {
                        "action_items": [
                            {
                                "task": "Ship the launch checklist",
                                "owner": "Alex Morgan",
                                "deadline_text": "Friday",
                                "commitment_status": "confirmed",
                                "evidence_quote": "ship the checklist by Friday",
                                "source_segment_positions": [0],
                            }
                        ]
                    }
                ),
            )
        return httpx.Response(
            200,
            json=_gemini_json_response(
                {
                    "topics": [{"label": "Launch Checklist Delivery", "evidence_segment_positions": [0]}],
                    "chapters": [
                        {
                            "title": "Launch Checklist Alignment",
                            "description": "Alex Morgan committed to shipping the launch checklist by Friday.",
                            "start_segment_pos": 0,
                            "end_segment_pos": 0,
                        }
                    ],
                    "notes": {
                        "meeting_purpose": "Align on launch checklist timeline.",
                        "discussion_highlights": ["Alex Morgan confirmed delivery by Friday."],
                        "key_findings_and_metrics": [],
                        "decisions_made": ["Alex Morgan will ship the checklist by Friday."],
                        "open_questions_and_unresolved": [],
                        "risks_and_blockers": [],
                        "evidence_segment_positions": [0],
                    },
                }
            ),
        )

    _patch_httpx_for_gemini(monkeypatch, ok_handler)
    created = client.post(
        "/api/meetings",
        json={
            "title": "Rollback Atomicity Test",
            "channel_slug": "product",
            "source": "upload",
            "participants": ["Alex Morgan"],
            "transcript_format": "plaintext",
            "transcript": "Alex Morgan: I'll ship the checklist by Friday.",
        },
    ).json()
    mid = created["id"]

    # Force a DB commit failure mid-regeneration after delete(SummaryPoint/Chapter/Topic/ActionItem)
    orig_commit = Session.commit

    def failing_commit(self):
        raise RuntimeError("Simulated SQLite write failure")

    monkeypatch.setattr(Session, "commit", failing_commit)
    with pytest.raises(RuntimeError, match="Simulated SQLite write failure"):
        client.post(f"/api/meetings/{mid}/regenerate")

    monkeypatch.setattr(Session, "commit", orig_commit)

    # All prior Phase 2, Phase 3, and Phase 4 records must remain completely intact after rollback
    after = client.get(f"/api/meetings/{mid}").json()
    assert after["summary"] == created["summary"]
    assert after["key_points"] == created["key_points"]
    assert after["topics"] == created["topics"]
    assert after["chapters"] == created["chapters"]
    assert after["action_items"] == created["action_items"]
