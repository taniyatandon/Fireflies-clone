import json
import logging
from pathlib import Path

from dotenv import load_dotenv
import httpx
from pydantic import BaseModel
import pytest

import app.config as app_config
from app.config import BACKEND_ROOT, get_settings
from app.models.meeting import Participant, TranscriptSegment
from app.services.ai_insights_service import AIInsightsService, LLMInsightsPayload
from app.services.llm import (
    GeminiProvider,
    LLMRouter,
    OllamaProvider,
    ProviderConfigError,
    ProviderInvalidOutputError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    build_default_llm_router,
)
from app.services.llm.base import inline_json_schema_refs


class _TinySchema(BaseModel):
    title: str
    count: int


def _sample_llm_payload_dict() -> dict:
    return {
        "summary": {
            "overview": "Alex Morgan and Priya Shah aligned on the Wednesday release timeline.",
            "discussion_highlights": ["Reviewed onboarding drop-off"],
            "key_facts_and_metrics": ["Completion rate is 61%"],
            "decisions_made": ["Keep email verification enabled"],
            "unresolved_questions": ["Whether to add interactive tour"],
            "risks_and_concerns": ["Dashboard query latency"],
            "follow_ups": ["Review profiling findings Friday"],
            "notes": "Structured meeting summary notes.",
        },
        "key_points": ["Completion rate dropped to 61%."],
        "topics": [{"topic": "onboarding", "subtopics": ["completion rate", "verification"]}],
        "chapters": [
            {
                "title": "Onboarding Review",
                "start_segment_pos": 0,
                "end_segment_pos": 1,
                "summary": "Reviewed registration metrics and verification steps.",
            }
        ],
        "action_items": [
            {
                "text": "Prepare verification improvements",
                "owner": "Priya Shah",
                "deadline_text": "by Wednesday",
                "due_date_iso": None,
                "due_date_status": "unresolved",
                "commitment_status": "confirmed",
                "evidence_quote": "I'll propose verification improvements by Wednesday.",
                "source_segment_pos": 1,
            },
            {
                "text": "Bogus task for nonexistent person",
                "owner": "Hallucinated Person",
                "deadline_text": None,
                "due_date_iso": None,
                "due_date_status": None,
                "commitment_status": "confirmed",
                "evidence_quote": "Some line",
                "source_segment_pos": 0,
            },
        ],
    }


def _sample_segments_and_participants() -> tuple[list[TranscriptSegment], list[Participant]]:
    participants = [
        Participant(id=10, meeting_id=1, name="Alex Morgan", role="host", avatar_color="#6E49F2"),
        Participant(id=11, meeting_id=1, name="Priya Shah", role="guest", avatar_color="#0D9488"),
    ]
    segments = [
        TranscriptSegment(
            id=100,
            meeting_id=1,
            speaker_id=10,
            speaker_label="Alex Morgan",
            start_ms=0,
            end_ms=8000,
            text="Onboarding completion rate is 61 percent.",
            position=0,
        ),
        TranscriptSegment(
            id=101,
            meeting_id=1,
            speaker_id=11,
            speaker_label="Priya Shah",
            start_ms=8000,
            end_ms=16000,
            text="I'll propose verification improvements by Wednesday.",
            position=1,
        ),
    ]
    return segments, participants


def test_settings_defaults_and_env_override(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # Verify BACKEND_ROOT points directly to backend/ so backend/.env loads automatically.
    assert BACKEND_ROOT == Path(app_config.__file__).resolve().parents[1]
    assert BACKEND_ROOT.name == "backend"
    assert (BACKEND_ROOT / ".env.example").is_file()

    # Verify loading a .env file populates get_settings() cleanly without breaking overrides.
    fake_env = tmp_path / ".env"
    fake_env.write_text("GEMINI_API_KEY=dotenv-test-key\nGEMINI_MODEL=gemini-3.5-flash\n", encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    assert load_dotenv(fake_env, override=True) is True
    get_settings.cache_clear()
    loaded = get_settings()
    assert loaded.gemini_api_key == "dotenv-test-key"
    assert loaded.gemini_model == "gemini-3.5-flash"

    get_settings.cache_clear()
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)

    cfg = get_settings()
    assert cfg.gemini_model == "gemini-3.5-flash-lite"
    assert cfg.gemini_api_key is None
    assert cfg.ollama_base_url is None
    assert cfg.llm_max_retries == 1

    router = build_default_llm_router(cfg)
    assert router.has_configured_provider() is False

    get_settings.cache_clear()
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-pro")
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-9999")
    cfg2 = get_settings()
    assert cfg2.gemini_model == "gemini-2.5-pro"
    assert cfg2.gemini_api_key == "test-secret-key-9999"
    get_settings.cache_clear()


def test_gemini_schema_inlining_and_mocked_responses() -> None:
    resolved = inline_json_schema_refs(LLMInsightsPayload.model_json_schema())
    assert "$defs" not in resolved
    assert "title" not in resolved
    chapter_item_schema = resolved["properties"]["chapters"]["items"]
    assert "title" in chapter_item_schema["required"]
    assert "title" in chapter_item_schema["properties"]
    assert chapter_item_schema["properties"]["title"]["type"] == "string"
    assert "title" not in chapter_item_schema["properties"]["title"]
    assert "maxLength" not in chapter_item_schema["properties"]["title"]
    assert "maxItems" not in resolved["properties"]["chapters"]
    assert "minimum" not in chapter_item_schema["properties"]["start_segment_pos"]
    assert "default" not in resolved["properties"]["action_items"]["items"]["properties"]["commitment_status"]

    seen_headers: dict[str, str] = {}
    seen_url = ""

    def ok_handler(request: httpx.Request) -> httpx.Response:
        nonlocal seen_url
        seen_url = str(request.url)
        seen_headers.update(dict(request.headers))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps({"title": "Sync", "count": 2})}]}}
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(ok_handler))
    provider = GeminiProvider(api_key="super-secret-value", model="gemini-2.5-flash", client=client)
    parsed = provider.generate_structured(
        system_prompt="sys",
        user_prompt="usr",
        response_schema=_TinySchema,
    )
    assert parsed == _TinySchema(title="Sync", count=2)
    assert seen_headers.get("x-goog-api-key") == "super-secret-value"
    assert "super-secret-value" not in seen_url

    # Error mappings
    def make_client(status_code: int, body: dict | str) -> httpx.Client:
        def _h(_req: httpx.Request) -> httpx.Response:
            if isinstance(body, str):
                return httpx.Response(status_code, content=body.encode("utf-8"))
            return httpx.Response(status_code, json=body)
        return httpx.Client(transport=httpx.MockTransport(_h))

    with pytest.raises(ProviderRateLimitError):
        GeminiProvider(api_key="k", client=make_client(429, {})).generate_structured(
            system_prompt="s", user_prompt="u", response_schema=_TinySchema
        )
    with pytest.raises(ProviderUnavailableError):
        GeminiProvider(api_key="k", client=make_client(503, {})).generate_structured(
            system_prompt="s", user_prompt="u", response_schema=_TinySchema
        )
    with pytest.raises(ProviderConfigError):
        GeminiProvider(api_key="k", client=make_client(403, {})).generate_structured(
            system_prompt="s", user_prompt="u", response_schema=_TinySchema
        )
    with pytest.raises(ProviderInvalidOutputError):
        GeminiProvider(
            api_key="k",
            client=make_client(200, {"candidates": [{"content": {"parts": [{"text": "not json"}]}}]}),
        ).generate_structured(system_prompt="s", user_prompt="u", response_schema=_TinySchema)

    def timeout_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=req)

    with pytest.raises(ProviderTimeoutError):
        GeminiProvider(
            api_key="k",
            client=httpx.Client(transport=httpx.MockTransport(timeout_handler)),
        ).generate_structured(system_prompt="s", user_prompt="u", response_schema=_TinySchema)


def test_ollama_fast_skip_when_offline_or_unconfigured() -> None:
    unconfigured = OllamaProvider(base_url=None, model=None)
    assert unconfigured.is_configured() is False

    def conn_err(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=req)

    offline = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        model="llama3.1:8b",
        client=httpx.Client(transport=httpx.MockTransport(conn_err)),
    )
    with pytest.raises(ProviderUnavailableError) as exc_info:
        offline.generate_structured(system_prompt="s", user_prompt="u", response_schema=_TinySchema)
    assert exc_info.value.retryable is False


def test_router_bounded_retry_failover_and_secret_redaction(caplog: pytest.LogCaptureFixture) -> None:
    secret = "AIzaSySecretTokenDoNotLeak"
    gemini_calls = 0
    ollama_calls = 0

    def flaky_gemini(req: httpx.Request) -> httpx.Response:
        nonlocal gemini_calls
        gemini_calls += 1
        if gemini_calls == 1:
            return httpx.Response(429, json={"error": "quota"})
        raise httpx.ReadTimeout(f"timeout calling with {secret}", request=req)

    def ok_ollama(_req: httpx.Request) -> httpx.Response:
        nonlocal ollama_calls
        ollama_calls += 1
        return httpx.Response(
            200,
            json={"message": {"content": json.dumps({"title": "Fallback OK", "count": 5})}},
        )

    gemini = GeminiProvider(
        api_key=secret,
        client=httpx.Client(transport=httpx.MockTransport(flaky_gemini)),
    )
    ollama = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        model="llama3.1:8b",
        client=httpx.Client(transport=httpx.MockTransport(ok_ollama)),
    )
    router = LLMRouter([gemini, ollama], max_retries=1, enabled=True, secret_values=(secret,))

    with caplog.at_level(logging.WARNING):
        result = router.generate_structured(
            system_prompt="s",
            user_prompt="u",
            response_schema=_TinySchema,
        )

    assert result == _TinySchema(title="Fallback OK", count=5)
    assert gemini_calls == 2  # 1 initial + 1 retry
    assert ollama_calls == 1
    assert secret not in caplog.text


def test_ai_insights_service_grounding_and_deterministic_fallback() -> None:
    segments, participants = _sample_segments_and_participants()

    # 1. Valid structured LLM output grounds timestamps/owners and rejects hallucinated owners
    def valid_gemini(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(_sample_llm_payload_dict())}]}}]},
        )

    ok_router = LLMRouter(
        [GeminiProvider(api_key="k", client=httpx.Client(transport=httpx.MockTransport(valid_gemini)))],
        max_retries=0,
    )
    service_ok = AIInsightsService(router=ok_router)
    res_llm = service_ok.generate_with_fallback(
        segments,
        participants=participants,
        system_prompt="sys",
        user_prompt="transcript",
    )
    assert res_llm.source == "llm"
    assert res_llm.notes.chapters[0].start_ms == 0
    assert res_llm.notes.action_items[0].assignee_id == 11
    assert res_llm.notes.action_items[0].assignee_label == "Priya Shah"
    assert res_llm.notes.action_items[0].source_segment_id == 101
    assert res_llm.notes.action_items[0].source_start_ms == 8000
    # Hallucinated owner must NOT be assigned
    assert res_llm.notes.action_items[1].assignee_id is None
    assert res_llm.notes.action_items[1].assignee_label is None

    # 2. Failed LLM falls back to deterministic extractive and reports source='extractive'
    def bad_gemini(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "{invalid"}]}}]})

    bad_router = LLMRouter(
        [GeminiProvider(api_key="k", client=httpx.Client(transport=httpx.MockTransport(bad_gemini)))],
        max_retries=1,
    )
    service_fail = AIInsightsService(router=bad_router)
    res_fallback = service_fail.generate_with_fallback(
        segments,
        participants=participants,
        system_prompt="sys",
        user_prompt="transcript",
    )
    assert res_fallback.source == "extractive"
    assert len(res_fallback.notes.action_items) == 1
    assert res_fallback.notes.action_items[0].assignee_id == 11
