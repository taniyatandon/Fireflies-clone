import json

from fastapi.testclient import TestClient
import httpx
import pytest

from app.config import get_settings
from app.models.meeting import Participant, TranscriptSegment
from app.services.ai_insights_service import AIInsightsService
from app.services.llm import GeminiProvider, LLMRouter


def _mock_gemini_summary_response(
    overview: str,
    overview_positions: list[int],
    key_points: list[tuple[str, list[int]]],
) -> dict:
    return {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                {
                                    "overview": overview,
                                    "overview_evidence_positions": overview_positions,
                                    "key_points": [
                                        {"point": pt, "evidence_segment_positions": pos}
                                        for pt, pos in key_points
                                    ],
                                }
                            )
                        }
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


def test_phase2_create_and_refresh_with_mocked_gemini_summary_and_keypoints(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    llm_calls = 0

    def ok_handler(req: httpx.Request) -> httpx.Response:
        nonlocal llm_calls
        llm_calls += 1
        body = json.loads(req.content.decode("utf-8"))
        sys_inst = body["system_instruction"]["parts"][0]["text"]
        if "grounded Topics, discussion-based Chapters" in sys_inst:
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "topics": [
                                                    {"label": "Onboarding Completion", "evidence_segment_positions": [1]},
                                                    {"label": "Dashboard Latency", "evidence_segment_positions": [0]},
                                                ],
                                                "chapters": [
                                                    {
                                                        "title": "Onboarding and Latency Review",
                                                        "description": "Reviewed 61% completion and 5-second latency.",
                                                        "start_segment_pos": 0,
                                                        "end_segment_pos": 4,
                                                    }
                                                ],
                                                "notes": {
                                                    "meeting_purpose": "Review onboarding metrics and dashboard latency.",
                                                    "discussion_highlights": ["Reviewed verification simplification and release target."],
                                                    "key_findings_and_metrics": ["61% onboarding completion and 5 seconds dashboard load."],
                                                    "decisions_made": ["Keep verification and simplify UX."],
                                                    "open_questions_and_unresolved": ["January 15 target remains tentative."],
                                                    "risks_and_blockers": [],
                                                    "evidence_segment_positions": [0, 1, 2, 4],
                                                },
                                            }
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                },
            )
        if "action-item extractor" in sys_inst:
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": json.dumps({"action_items": []})}]}}]},
            )
        return httpx.Response(
            200,
            json=_mock_gemini_summary_response(
                overview=(
                    "Maya Lin, Daniel Carter, and Priya Shah reviewed onboarding metrics (61% completion rate) "
                    "and dashboard latency (~5 seconds). They agreed to keep email verification enabled while "
                    "Priya proposes improvements by Thursday, and set January 15 as a tentative release target."
                ),
                overview_positions=[0, 1, 2, 3, 4],
                key_points=[
                    ("Onboarding completion rate dropped to 61% amid verification confusion.", [1, 2]),
                    ("Team rejected removing email verification; Priya Shah will propose improvements by Thursday.", [2, 3]),
                    ("January 15 remains a tentative release target pending performance work.", [4]),
                    ("Dashboard loading takes roughly 5 seconds and requires profiling.", [0, 4]),
                ],
            ),
        )

    _patch_httpx_for_gemini(monkeypatch, ok_handler)

    transcript = (
        "Host: Maya Lin\n"
        "Participants: Maya Lin, Daniel Carter, Priya Shah\n"
        "Maya Lin: Welcome everyone. Let's review onboarding and dashboard latency (~5 seconds).\n"
        "Daniel Carter: Onboarding completion rate dropped to 61%.\n"
        "Priya Shah: Users find verification confusing, so let's keep it but simplify.\n"
        "Priya Shah: I will propose two verification improvements by Thursday.\n"
        "Maya Lin: January 15 is our tentative release target pending profiling."
    )

    res = client.post(
        "/api/meetings",
        json={
            "title": "Weekly Product Sync",
            "channel_slug": "product",
            "source": "upload",
            "participants": [],
            "transcript_format": "plaintext",
            "transcript": transcript,
        },
    )
    assert res.status_code == 201, res.text
    detail = res.json()

    # Phases 2, 3, and 4 make 3 LLM calls on create (summary/key-points, topics/chapters/notes, action items).
    assert llm_calls == 3
    assert detail["summary"]["source"] == "llm"
    assert "61% completion rate" in detail["summary"]["overview"]
    assert "tentative release target" in detail["summary"]["overview"]
    assert len(detail["key_points"]) == 4
    assert "Priya Shah" in detail["key_points"][1]["text"]

    # GET detail reads persisted SQLite records without invoking LLM again
    refetched = client.get(f"/api/meetings/{detail['id']}")
    assert refetched.status_code == 200
    assert llm_calls == 3
    assert refetched.json()["summary"]["source"] == "llm"
    assert refetched.json()["summary"]["overview"] == detail["summary"]["overview"]
    assert [kp["text"] for kp in refetched.json()["key_points"]] == [
        kp["text"] for kp in detail["key_points"]
    ]


def test_phase2_grounding_rejects_unsupported_claims_numbers_names_and_citations() -> None:
    participants = [
        Participant(id=1, meeting_id=1, name="Maya Lin", role="host", avatar_color="#6E49F2"),
        Participant(id=2, meeting_id=1, name="Priya Shah", role="guest", avatar_color="#0D9488"),
    ]
    segments = [
        TranscriptSegment(
            id=10,
            meeting_id=1,
            speaker_id=1,
            speaker_label="Maya Lin",
            start_ms=0,
            end_ms=8000,
            text="Registration increased by 20% and onboarding completion rate is 58%.",
            position=0,
        ),
        TranscriptSegment(
            id=11,
            meeting_id=1,
            speaker_id=2,
            speaker_label="Priya Shah",
            start_ms=8000,
            end_ms=16000,
            text="I will propose verification improvements by Wednesday.",
            position=1,
        ),
    ]

    def run_with_payload(payload_dict: dict):
        def _handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=payload_dict)

        provider = GeminiProvider(
            api_key="test-key",
            client=httpx.Client(transport=httpx.MockTransport(_handler)),
        )
        svc = AIInsightsService(router=LLMRouter([provider], max_retries=0, enabled=True))
        return svc.generate_summary_and_key_points(
            segments, participants=participants, meeting_title="Product Sync"
        )

    # 1. Unsupported metric (99%) rejected -> deterministic fallback
    bad_metric = run_with_payload(
        _mock_gemini_summary_response(
            "Registration increased by 99% across all regions.",
            [0],
            [("Completion rate hit 58%.", [0])],
        )
    )
    assert bad_metric.source == "extractive"

    # 2. Unsupported proper name (Jonathan Mercer) rejected -> deterministic fallback
    bad_name = run_with_payload(
        _mock_gemini_summary_response(
            "Maya Lin and Jonathan Mercer reviewed registration growth of 20%.",
            [0],
            [("Jonathan Mercer owns onboarding.", [0])],
        )
    )
    assert bad_name.source == "extractive"

    # 3. Non-existent segment citation (pos=99) rejected -> deterministic fallback
    bad_pos = run_with_payload(
        _mock_gemini_summary_response(
            "Maya Lin reviewed 20% registration growth and 58% completion.",
            [99],
            [("Priya Shah will improve verification.", [1])],
        )
    )
    assert bad_pos.source == "extractive"


def test_phase2_missing_credentials_timeout_and_fallback(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Missing API credentials -> falls back to deterministic extractive
    monkeypatch.setenv("LLM_ENABLED", "true")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    get_settings.cache_clear()

    res_no_key = client.post(
        "/api/meetings",
        json={
            "title": "No Key Meeting",
            "channel_slug": "product",
            "source": "upload",
            "participants": ["Alex Morgan"],
            "transcript_format": "plaintext",
            "transcript": "Alex Morgan: I will share the metrics report by Friday.",
        },
    )
    assert res_no_key.status_code == 201
    assert res_no_key.json()["summary"]["source"] == "extractive"

    # 2. Provider timeout -> deterministic extractive fallback without HTTP 500
    def timeout_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=req)

    _patch_httpx_for_gemini(monkeypatch, timeout_handler)
    res_timeout = client.post(
        "/api/meetings",
        json={
            "title": "Timeout Fallback Meeting",
            "channel_slug": "product",
            "source": "upload",
            "participants": ["Alex Morgan"],
            "transcript_format": "plaintext",
            "transcript": "Alex Morgan: I will share the metrics report by Friday.",
        },
    )
    assert res_timeout.status_code == 201
    assert res_timeout.json()["summary"]["source"] == "extractive"
    assert len(res_timeout.json()["key_points"]) >= 1


def test_phase2_regeneration_preserves_curated_action_items_topics_and_chapters(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Curated seeded summary stays untouched and rejects regeneration
    meetings = client.get("/api/meetings").json()
    curated = next(m for m in meetings if m["title"] == "Q1 roadmap review")
    curated_before = client.get(f"/api/meetings/{curated['id']}").json()
    assert curated_before["summary"]["source"] == "curated"

    curated_regen = client.post(f"/api/meetings/{curated['id']}/regenerate")
    assert curated_regen.status_code == 400
    assert curated_regen.json()["detail"] == "This summary was written by hand."
    curated_after = client.get(f"/api/meetings/{curated['id']}").json()
    assert curated_after["summary"]["overview"] == curated_before["summary"]["overview"]

    # 2. Create extractive meeting with disabled LLM first
    created = client.post(
        "/api/meetings",
        json={
            "title": "Regen Preservation Test",
            "channel_slug": "product",
            "source": "upload",
            "participants": ["Maya Lin", "Priya Shah"],
            "transcript_format": "plaintext",
            "transcript": (
                "Maya Lin: Registration increased by 20% while dashboard load stays near 5 seconds.\n"
                "Priya Shah: I will propose verification fixes by Wednesday."
            ),
        },
    ).json()
    assert created["summary"]["source"] == "extractive"
    meeting_id = created["id"]

    # Add a custom user action item and mark an action item completed
    added_ai = client.post(
        f"/api/meetings/{meeting_id}/action-items",
        json={"text": "User custom follow-up task", "assignee_label": "Ops"},
    ).json()
    existing_ai_id = created["action_items"][0]["id"]
    client.patch(
        f"/api/action-items/{existing_ai_id}",
        json={"text": "User edited task wording", "completed": True},
    )

    before_detail = client.get(f"/api/meetings/{meeting_id}").json()

    # 3. Enable mocked Gemini and regenerate -> ONLY summary.overview, summary.source, and key_points update!
    def regen_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_mock_gemini_summary_response(
                overview=(
                    "Maya Lin noted 20% registration growth and 5-second dashboard loading; "
                    "Priya Shah committed to verification fixes by Wednesday."
                ),
                overview_positions=[0, 1],
                key_points=[
                    ("Registration grew by 20%.", [0]),
                    ("Dashboard load time remains approximately 5 seconds.", [0]),
                    ("Priya Shah will propose verification fixes by Wednesday.", [1]),
                ],
            ),
        )

    _patch_httpx_for_gemini(monkeypatch, regen_handler)
    regen_res = client.post(f"/api/meetings/{meeting_id}/regenerate")
    assert regen_res.status_code == 200, regen_res.text
    after_detail = regen_res.json()

    assert after_detail["summary"]["source"] == "llm"
    assert "20% registration growth" in after_detail["summary"]["overview"]
    assert [kp["text"] for kp in after_detail["key_points"]] == [
        "Registration grew by 20%.",
        "Dashboard load time remains approximately 5 seconds.",
        "Priya Shah will propose verification fixes by Wednesday.",
    ]

    # Action items, user edits, completions, topics, chapters, and notes MUST remain unchanged
    assert after_detail["summary"]["notes"] == before_detail["summary"]["notes"]
    assert after_detail["topics"] == before_detail["topics"]
    assert after_detail["chapters"] == before_detail["chapters"]
    assert after_detail["action_items"] == before_detail["action_items"]
    assert any(i["id"] == added_ai["id"] for i in after_detail["action_items"])


def test_phase2_long_transcript_chunked_synthesis() -> None:
    participants = [Participant(id=1, meeting_id=1, name="Maya Lin", role="host", avatar_color="#6E49F2")]
    # > 28,000 chars triggers chunked summarization + synthesis pass
    long_text = "Onboarding completion rate is 58% and dashboard loading takes 5 seconds. " * 12
    segments = [
        TranscriptSegment(
            id=i + 1,
            meeting_id=1,
            speaker_id=1,
            speaker_label="Maya Lin",
            start_ms=i * 8000,
            end_ms=(i + 1) * 8000,
            text=long_text,
            position=i,
        )
        for i in range(40)
    ]

    call_count = 0

    def chunk_handler(_req: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(
            200,
            json=_mock_gemini_summary_response(
                overview="Maya Lin reviewed the 58% onboarding completion rate and 5-second dashboard delay.",
                overview_positions=[0, 39],
                key_points=[
                    ("Onboarding completion rate stands at 58%.", [0]),
                    ("Dashboard loading takes 5 seconds.", [39]),
                ],
            ),
        )

    provider = GeminiProvider(
        api_key="test-key",
        client=httpx.Client(transport=httpx.MockTransport(chunk_handler)),
    )
    svc = AIInsightsService(router=LLMRouter([provider], max_retries=0, enabled=True))
    res = svc.generate_summary_and_key_points(segments, participants=participants, meeting_title="Long Review")

    assert res.source == "llm"
    assert call_count >= 2  # chunk pass(es) + synthesis pass
    assert "58%" in res.overview
