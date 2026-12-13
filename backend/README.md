# Backend — FastAPI & SQLite

Independent Python backend built with FastAPI, SQLAlchemy 2.x, Pydantic v2, and SQLite for the Fireflies Clone post-meeting workspace.

---

## Architecture

```text
backend/
├── app/
│   ├── config.py              # Loads backend/.env and environment settings
│   ├── database.py            # SQLite engine (PRAGMA foreign_keys=ON), SessionLocal, init_db, additive migrations
│   ├── main.py                # FastAPI app, CORS middleware, lifespan (init_db + idempotent seed + participant sync)
│   ├── seed.py                # Default user (Alex Morgan), default channels, 6 curated demo meetings
│   ├── models/
│   │   └── meeting.py         # 10 ORM models (User, Channel, Meeting, Participant, TranscriptSegment, Summary, SummaryPoint, Chapter, Topic, ActionItem)
│   ├── schemas/               # Pydantic request/response schemas (meeting, action_item, meta, health)
│   ├── routers/               # HTTP route handlers: health, meta, meetings, action_items
│   ├── services/
│   │   ├── llm/               # GeminiProvider, optional OllamaProvider, LLMRouter (bounded retry + secret redaction)
│   │   ├── ai_insights_service.py  # Grounded AI Summary/Key Points, Action Items, Topics/Chapters/Structured Notes
│   │   ├── action_item_service.py  # Action-item CRUD + user-edit lock tracking
│   │   ├── exporter.py        # Markdown (.md) and Plain Text (.txt) export formatters
│   │   ├── health_service.py  # DB health probe
│   │   ├── meeting_service.py # Meeting CRUD, combined search/filtering, transactional regeneration
│   │   ├── notes_builder.py   # Deterministic heuristic fallback extractor
│   │   └── transcript_parser.py # Plaintext, WebVTT (.vtt), and JSON transcript parsing + metadata handling
│   └── utils/                 # Env/SQLite URL validation, topic normalization, deterministic avatar palette
├── tests/                     # Pytest regression suite (temporary isolated SQLite DBs)
├── data/                      # Local SQLite database directory (gitignored)
├── .env.example               # Example environment configuration
└── requirements.txt           # Python dependencies
```

---

## Installation & Startup (Windows PowerShell)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env -ErrorAction SilentlyContinue
uvicorn app.main:app --reload --port 8000
```

Startup automatically:
1. Creates `backend/data/app.db` (if missing) and executes `Base.metadata.create_all()`.
2. Runs safe additive SQLite migrations (`_migrate_channels_table`, `_migrate_chapters_table`, `_migrate_action_items_table`) without modifying existing rows.
3. Seeds `Alex Morgan`, five default channels (`product`, `sales`, `engineering`, `interviews`, `uploads`), and six curated demo meetings only when no meetings exist.
4. Backfills missing speaker participants via `sync_missing_transcript_participants(db)`.

---

## Environment Variables

Configure via `backend/.env` (copy from `backend/.env.example`):

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `APP_NAME` | Optional | `Fireflies Clone API` | FastAPI application title |
| `APP_ENV` | Optional | `development` | Runtime environment label |
| `DATABASE_URL` | Optional | `sqlite:///./data/app.db` | SQLite file URL (parent directory is auto-created; `:memory:` rejected outside tests) |
| `CORS_ORIGINS` | Optional | `http://localhost:3000,http://127.0.0.1:3000` | Comma-separated allowed browser origins |
| `LLM_ENABLED` | Optional | `true` | Enable LLM-backed insights (`false` forces deterministic heuristics) |
| `GEMINI_API_KEY` | Optional* | `""` | Google Gemini API key (`GOOGLE_API_KEY` also read; *required for live Gemini calls, falls back deterministically when unset) |
| `GEMINI_MODEL` | Optional | `gemini-3.5-flash-lite` | Primary Gemini model identifier |
| `GEMINI_BASE_URL` | Optional | `https://generativelanguage.googleapis.com/v1beta` | Gemini HTTP endpoint base |
| `LLM_TIMEOUT_SECONDS` | Optional | `30` | Timeout per LLM HTTP call (`>= 1.0`) |
| `LLM_MAX_RETRIES` | Optional | `1` | Retry cap (`0–3`; default router uses `max(cfg, 2)` with linear `1.2s * attempt` backoff) |
| `OLLAMA_BASE_URL` | Optional | `""` | Optional local Ollama server URL (`OLLAMA_HOST` fallback; skipped cleanly if unset) |
| `OLLAMA_MODEL` | Optional | `""` | Optional Ollama model name |
| `OLLAMA_CONNECT_TIMEOUT_SECONDS` | Optional | `1.5` | Fast connect timeout for local Ollama availability check |

---

## Database Schema & Migration Approach

All tables live in `app/models/meeting.py` with `PRAGMA foreign_keys=ON` enabled on every SQLite connection (`app/database.py`):

- **`users`:** Single default workspace owner (`id`, `name`, `email` UNIQUE, `job_title`, `avatar_color`, `created_at`).
- **`channels`:** Channels with unique `slug`, `visibility`, and additive nullable `description`.
- **`meetings`:** Meeting metadata (`owner_id` FK -> `users.id`, `channel_id` FK -> `channels.id`, `title`, `started_at`, `duration_seconds`, `language`, `source`, nullable `audio_url`, timestamps). Parent deletes cascade (`participants`, `segments`, `summary`, `summary_points`, `chapters`, `topics`, `action_items`).
- **`participants`:** Distinct host/guest attendees per meeting (`role`: `host` \| `guest`). Deleting a participant referenced by `transcript_segments.speaker_id` is blocked (`ON DELETE RESTRICT` -> HTTP `409 Conflict` in `patch_meeting`).
- **`transcript_segments`:** Millisecond-timed turns (`start_ms`, `end_ms`, `speaker_id`, `speaker_label`, `text`, `position`), indexed on `(meeting_id, start_ms)`.
- **`summaries` & `summary_points`:** 1:1 `Summary` (`overview`, `notes`, `source` = `'curated' | 'extractive' | 'llm'`) and ordered bullet `SummaryPoint` rows.
- **`chapters`:** Discussion outline segments (`title`, `start_ms`, additive nullable `end_ms`, `body`, `position`).
- **`topics`:** Normalized lowercase labels (`UniqueConstraint(meeting_id, label)`), formatted in Title Case on API responses.
- **`action_items`:** Tasks with nullable `assignee_id` (`ON DELETE SET NULL`), `assignee_label`, deadline fields (`due_date`, `due_date_text`, `due_date_status`), `commitment_status`, segment evidence (`source_segment_id` `SET NULL`, `source_start_ms`), `completed`, `completed_at`, and `is_user_edited`.

**Additive Migrations (`database.py`):** Existing SQLite databases are upgraded in-place on startup via `PRAGMA table_info(...)` inspections and safe `ALTER TABLE ... ADD COLUMN` statements (`_migrate_channels_table`, `_migrate_chapters_table`, `_migrate_action_items_table`) without dropping or resetting user data.

---

## API Router Overview

- **Health (`app/routers/health.py`):**
  - `GET /health`, `GET /api/health`
- **Meta, Channels & Search (`app/routers/meta.py`):**
  - `GET /api/me`
  - `GET /api/channels`, `POST /api/channels`
  - `GET /api/search?q=`
- **Meetings (`app/routers/meetings.py`):**
  - `GET /api/meetings` (filters: `q`, `participant`, `date`, `duration`, `source`, `channel`, `hosted`, `topic`, `sort`)
  - `POST /api/meetings` (JSON body + pasted `plaintext`/`vtt`/`json` transcript)
  - `POST /api/meetings/upload` (`multipart/form-data` `.txt`/`.vtt`/`.json` upload, max 2 MB UTF-8)
  - `GET /api/meetings/{meeting_id}`, `PATCH /api/meetings/{meeting_id}`, `DELETE /api/meetings/{meeting_id}`
  - `POST /api/meetings/{meeting_id}/regenerate` (`400` on `curated` meetings)
  - `GET /api/meetings/{meeting_id}/export?format=md|txt`
- **Action Items (`app/routers/action_items.py`):**
  - `POST /api/meetings/{meeting_id}/action-items`
  - `PATCH /api/action-items/{item_id}`
  - `DELETE /api/action-items/{item_id}`

---

## LLM Processing & Fallback Flow

1. `transcript_parser.py` parses pasted/uploaded transcripts, rejects overlapping or backward timestamps, normalizes cues to milliseconds, separates standalone titles and metadata (`Host`, `Participants`, `Date`), and resolves speaker identities without guessing unstated hosts.
2. `AIInsightsService` (`app/services/ai_insights_service.py`) executes three grounded structured passes through `LLMRouter` (`GeminiProvider` -> optional `OllamaProvider`):
   - **Phase 2:** `generate_summary_and_key_points` (`LLMSummaryAndKeyPointsPayload`)
   - **Phase 3:** `generate_action_items` (`LLMActionItemsPayload`)
   - **Phase 4:** `generate_topics_chapters_and_notes` (`LLMTopicsChaptersNotesPayload`)
3. For long transcripts (`> 28,000` chars), section chunking preserves global `[pos=...]` indices and timestamps before consolidation.
4. Every LLM output runs through strict validators (`validate_summary_and_key_points`, `validate_llm_action_items`, `validate_topics_chapters_and_notes`) verifying segment citations, transcript-supported numbers/metrics/names, disjoint chronological chapter spans, non-generic deduplicated topics, and decision vs. proposal classification (`_sanitize_note_decision_classification`).
5. **Creation vs. Regeneration Fallback:**
   - On meeting creation/upload, any provider failure or validation rejection falls back transparently to deterministic `build_extractive_notes`.
   - On regeneration (`regenerate_meeting_notes`), all AI generation finishes before any DB writes inside one atomic transaction; failed/fallback LLM passes preserve already-persisted valid sections (Phase 2 overview/key points, Phase 4 topics/chapters/notes, and Phase 3 existing persisted action items) while keeping manually edited (`is_user_edited=True`) and `completed=True` tasks untouched. Provider errors and keys are never exposed in API responses.

---

## Testing

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

- Tests use isolated temporary SQLite databases via `conftest.py` and mocked `httpx` transports (live Gemini calls are disabled by default during tests).
- Latest verified test run: **83 passed, 0 failed**.

---

## Important Assumptions & Limitations

- Single default logged-in user (`Alex Morgan`); no real authentication or multi-tenant permissions.
- Audio playback files are not generated; `audio_url` defaults to `null` on seeded/uploaded meetings.
- No live meeting bot or real speech-to-text pipeline; inputs are text/VTT/JSON transcripts.
- Total LLM outage during regeneration of existing persisted insights returns HTTP `200` with existing data preserved unchanged.
