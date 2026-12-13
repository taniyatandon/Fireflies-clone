# Fireflies Clone — Post-Meeting Workspace

A Fireflies.ai-inspired **post-meeting intelligence workspace** for reviewing meeting libraries, reading synchronized speaker-labeled transcripts, generating AI summaries, action items, topics, chapters, and structured meeting notes, and managing post-meeting follow-ups.

This application focuses on **post-meeting workflows** (library organization, playback/timeline synchronization, transcript search, structured AI insights, and CRUD persistence) rather than real-time meeting attendance or live audio transcription. New meetings are created by pasting transcript text or uploading `.txt`, `.vtt`, or `.json` files.

---

## Table of Contents

- [1. Project Overview](#1-project-overview)
- [2. Features](#2-features)
- [3. Technology Stack](#3-technology-stack)
- [4. System Architecture](#4-system-architecture)
- [5. Database Schema](#5-database-schema)
- [6. API Reference](#6-api-reference)
- [7. Installation and Setup](#7-installation-and-setup)
- [8. Environment Variables](#8-environment-variables)
- [9. Assumptions and Limitations](#9-assumptions-and-limitations)
- [10. Testing](#10-testing)
- [11. Repository Structure](#11-repository-structure)

---

## 1. Project Overview

Users open the workspace already signed in as the seeded default product owner (`Alex Morgan`). Six curated demo meetings are automatically seeded into SQLite on first startup so every core feature can be exercised immediately without manual setup.

Core workflow:
1. Browse, search, filter, and sort meetings in the **Meetings Library**.
2. Open any meeting in the two-pane **Meeting Notepad** (`SummaryPane` on the left, `TranscriptPane` on the right).
3. Scrub the timeline or click transcript lines/chapters to synchronize the active segment and scroll position, or filter by speaker and search within the transcript.
4. Create new meetings from pasted transcripts or uploaded `.txt`, `.vtt`, or `.json` files with automatic structured insight extraction, edit metadata/action items, regenerate insights, and export summaries/transcripts.

---

## 2. Features

### Implemented Features

- **Meetings Library & Dashboard (`/meetings`, `/uploads`)**
  - Date-grouped meeting rows displaying capture-source icon, title, channel badge, start time, duration, host, participant avatars, summary preview, and clickable topic pills.
  - Combined filtering by search query (`q`), participant, date window (`today`, `7d`, `14d`, `30d`), duration bucket (`<15m`, `15–30m`, `30–60m`, `60–90m`, `90m+`), capture source, channel, host (`me` / `shared`), and topic, plus recency sorting (`newest` / `oldest`).
  - Sidebar views (`Meetings`, `My meetings`, `Shared with me`, `Uploads`), custom channel creation (`+` button -> `POST /api/channels`), global command search (`Ctrl+K`), contextual row actions (`Details`, `Rename / edit`, `Copy link`, `Download .md/.txt`, `Delete`), skeleton loading states, and filter-reset empty states.
- **Meeting Notepad & Timeline Sync (`/meetings/[id]`)**
  - Independent scrollable **Notes** panel and **Transcript** panel.
  - Interactive speaker-labeled transcript lines with avatars and millisecond-accurate timestamps.
  - Compact media/timeline bar (`PlayerBar`) displaying chapter tick markers, scrub slider, active-line highlighting, click-line-to-seek, scroll-pause detection with **Sync** recovery control, `Previous/Next segment` stepping when audio is unavailable, and real `<audio>` playback controls (`Play/Pause`, `±15s`, `0.75x–2x` speed) when `audio_url` is present.
  - In-transcript **Find bar** highlighting matched terms with match count and prev/next jump-to-segment navigation, plus speaker filter pills.
- **AI Summary, Action Items, Topics, Chapters & Notes**
  - Backend-only LLM generation via Google Gemini (`gemini-3.5-flash-lite` by default), optional local Ollama fallback, and deterministic heuristic fallback (`notes_builder.py`):
    - **Overview & Key Points:** Contextual synthesis preserving numbers, metrics, dates, and confirmed decisions vs. tentative proposals.
    - **Action Items:** Extracts genuine commitments, direct delegations, resolved first-person owners, stated deadlines, and source segment evidence (`source_segment_id`, `source_start_ms`), deduplicated and rejecting unapproved suggestions/pleasantries.
    - **Topics:** 3–8 normalized discussion themes supporting `/meetings?topic=...` filtering, excluding generic single-word filler.
    - **Discussion Chapters:** Subject-transition boundaries (`start_ms` and nullable `end_ms`) merged cleanly without isolated closing-remark chapters; clicking a chapter seeks directly to `start_ms`.
    - **Structured Notes:** Plain-text sectioned notes (`Meeting purpose`, `Discussion highlights`, `Key findings and metrics`, `Decisions made`, `Open questions and unresolved issues`, `Risks and blockers`) distinguishing confirmed decisions from proposed follow-ups and unapproved suggestions.
  - **Safe Regeneration (`POST /api/meetings/{id}/regenerate`):** Blocked (`400`) on `curated` demo meetings; preserves manually created, edited (`is_user_edited=True`), and completed tasks, and preserves existing valid persisted sections if a provider fails.
- **Meeting & Action-Item Management (CRUD) & Exports**
  - Create meetings via pasted text (`plaintext`, `vtt`, `json`) or file upload (`.txt`, `.vtt`, `.json`, up to 2 MB UTF-8).
  - Edit meeting title, channel, and participants (guarding referenced transcript speakers with `409 Conflict`).
  - Delete meetings with confirmation dialog and cascading database cleanup.
  - Add, edit text/assignee, toggle completion, and delete action items.
  - Export meetings as Markdown (`.md`) or plain text (`.txt`), and copy summary text or direct deep links to the clipboard.
- **Shell, Theme & UX Signals**
  - Light and Dark themes (`ThemeProvider` + pre-hydration theme script) persisted in `localStorage`, switchable from `TopBar`, `UserMenu`, and `Settings`.
  - Toast feedback (`sonner`) for create, edit, regenerate, delete, export, copy, and error states.

### Intentional Placeholders & Out-of-Scope Items

| Area | Status in This Build |
| --- | --- |
| Live meeting bot (`/notetaker`) | Designed placeholder ("Coming Soon"); meetings are imported via transcript upload or paste. |
| Real speech-to-text / audio transcription | Out of scope; `.txt`, `.vtt`, `.json` transcripts are parsed directly. |
| Third-party integrations (`/integrations`) | Designed placeholder listing planned Zoom, Google Meet, Calendar, Slack, Notion, CRM connectors. |
| Multi-user auth & team permissions (`ShareDialog`, `Settings`) | Single default user (`Alex Morgan`); team controls labeled coming soon, while Copy Link copies the real URL. |
| PDF export, segment comments/soundbites, Q&A meeting chat | Not implemented in this build (`.md` and `.txt` exports are implemented). |

---

## 3. Technology Stack

- **Frontend (`frontend/package.json`)**
  - **Framework:** Next.js `16.5.1` (App Router, TypeScript `^5`, Turbopack), React `19.3.1`
  - **Styling & UI:** Tailwind CSS `4.3.3`, shadcn/ui (`4.24.1`), `@base-ui/react`, Lucide React (`^1.91.0`), `sonner` toasts
  - **State, HTTP & Forms:** Axios (`^1.22.0`), TanStack Query (`^5.108.7`), React Hook Form (`^7.93.0`), Zod (`^4.6.7`), `@hookform/resolvers`
- **Backend (`backend/requirements.txt`)**
  - **Framework:** Python, FastAPI (`>=0.115.0,<1.0.0`), Uvicorn (`>=0.32.0,<1.0.0`), `python-multipart`
  - **ORM & Validation:** SQLAlchemy `>=2.0.36,<3.0.0`, Pydantic `>=2.10.0,<3.0.0`, `python-dotenv`
  - **Database:** SQLite with `PRAGMA foreign_keys=ON`
  - **AI & Testing:** Google Gemini REST API + optional Ollama HTTP client over `httpx` (`>=0.27.0,<1.0.0`), Pytest (`>=8.3.0,<9.0.0`)

---

## 4. System Architecture

```mermaid
flowchart LR
    Browser["Browser UI (Next.js App Router)"] -->|"/api/* via Axios"| Proxy["Next.js Rewrite Proxy (API_URL)"]
    Proxy -->|"HTTP"| API["FastAPI App (Routers & Services)"]
    API --> Parser["Transcript Parser (.txt / .vtt / .json)"]
    Parser --> Notes["Notes & Insights Pipeline"]
    Notes -->|"1. Primary"| Gemini["GeminiProvider (structured JSON)"]
    Notes -->|"2. Optional local fallback"| Ollama["OllamaProvider"]
    Notes -->|"3. Deterministic fallback"| Heuristic["notes_builder.py"]
    Notes --> Validator["Pydantic + Grounding Validators"]
    Validator --> SQLite["SQLite (SQLAlchemy 2.x, data/app.db)"]
```

### Request & Insight Generation Flow

1. **API Proxy:** Frontend components use the centralized Axios client (`baseURL: "/api"`). `frontend/next.config.ts` validates `API_URL` and rewrites `/api/:path*` to `${API_URL}/api/:path*`.
2. **Transcript Processing (`transcript_parser.py`):** Normalizes `.txt`, `.vtt`, and `.json` inputs, extracts optional header metadata (`Title`, `Host`, `Participants`, `Date`), validates timestamps and ordering, maps timestamps to integer milliseconds, and resolves speakers/participants cleanly.
3. **LLM Insights Pipeline (`ai_insights_service.py` + `services/llm/`):**
   - `LLMRouter` invokes `GeminiProvider` first (`gemini-3.5-flash-lite`, configurable), optionally tries `OllamaProvider` when `OLLAMA_BASE_URL` and `OLLAMA_MODEL` are configured, and uses bounded retries with linear backoff (`1.2s * attempt`) on retryable errors without exposing provider errors or secrets.
   - Transcripts above `28,000` characters use contiguous/overlapping chunking (`20,000`-char chunks) plus hierarchical consolidation while preserving global `[pos=...]` indices and timestamps.
   - Separate grounded structured calls generate **Summary & Key Points** (Phase 2), **Action Items** (Phase 3), and **Topics, Chapters & Structured Notes** (Phase 4). Every payload passes strict Pydantic + transcript grounding checks (valid citations, supported numbers/metrics/names, chapter chronological bounds, generic-topic filtering, decision vs. unapproved-proposal separation) or falls back safely to deterministic `notes_builder.py`.

---

## 5. Database Schema

SQLite is initialized in `backend/app/database.py` via `Base.metadata.create_all()` plus safe additive column migrations (`channels.description`, `chapters.end_ms`, `action_items.*`). `PRAGMA foreign_keys=ON` is enforced per connection.

```mermaid
erDiagram
    USERS ||--o{ MEETINGS : owns
    CHANNELS ||--o{ MEETINGS : organizes
    MEETINGS ||--o{ PARTICIPANTS : includes
    MEETINGS ||--o{ TRANSCRIPT_SEGMENTS : contains
    MEETINGS ||--|| SUMMARIES : has
    MEETINGS ||--o{ SUMMARY_POINTS : highlights
    MEETINGS ||--o{ CHAPTERS : contains
    MEETINGS ||--o{ TOPICS : has
    MEETINGS ||--o{ ACTION_ITEMS : tracks
    PARTICIPANTS ||--o{ TRANSCRIPT_SEGMENTS : speaks
    PARTICIPANTS ||--o{ ACTION_ITEMS : assigned
    TRANSCRIPT_SEGMENTS ||--o{ ACTION_ITEMS : evidences
```

| Table | Purpose | Key Columns & Constraints |
| --- | --- | --- |
| `users` | Default single-user profile | `id` (PK), `name`, `email` (UNIQUE), `job_title`, `avatar_color`, `created_at` |
| `channels` | Workspace channels (`product`, `sales`, `engineering`, `interviews`, `uploads`, custom) | `id` (PK), `name`, `slug` (UNIQUE), `visibility`, `description` (nullable) |
| `meetings` | Core meeting record | `id` (PK), `owner_id` (FK -> `users.id`), `channel_id` (FK -> `channels.id`), `title` (IDX), `started_at` (IDX), `duration_seconds`, `language`, `source`, `audio_url` (nullable), `created_at`, `updated_at` |
| `participants` | Meeting host/guest entries (`role`: `host` \| `guest`) | `id` (PK), `meeting_id` (FK `CASCADE`, IDX), `name`, `email` (nullable), `role`, `avatar_color` |
| `transcript_segments` | Ordered speaker turns in milliseconds | `id` (PK), `meeting_id` (FK `CASCADE`, IDX), `speaker_id` (FK -> `participants.id` `ON DELETE RESTRICT`), `speaker_label`, `start_ms`, `end_ms`, `text`, `position`; index `(meeting_id, start_ms)` |
| `summaries` | 1:1 overview, structured notes, provenance | `id` (PK), `meeting_id` (FK `CASCADE`, UNIQUE), `overview`, `notes`, `source` (`curated` \| `extractive` \| `llm`), `template` |
| `summary_points` | Ordered bulleted key points | `id` (PK), `meeting_id` (FK `CASCADE`, IDX), `text`, `position` |
| `chapters` | Chronological discussion outline markers | `id` (PK), `meeting_id` (FK `CASCADE`, IDX), `title`, `start_ms`, `end_ms` (nullable), `body`, `position` |
| `topics` | Normalized thematic topic labels | `id` (PK), `meeting_id` (FK `CASCADE`, IDX), `label`, `position`; unique `(meeting_id, label)` |
| `action_items` | Tracked tasks, deadlines, evidence, user-edit lock | `id` (PK), `meeting_id` (FK `CASCADE`, IDX), `assignee_id` (FK -> `participants.id` `SET NULL`), `assignee_label`, `text`, `due_date`, `due_date_text`, `due_date_status`, `commitment_status`, `source_segment_id` (FK -> `transcript_segments.id` `SET NULL`), `source_start_ms`, `completed`, `completed_at`, `is_user_edited`, `position`, `created_at` |

---

## 6. API Reference

All browser endpoints are served under `/api` (plus `/health`):

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health`, `/api/health` | API and SQLite connectivity check |
| `GET` | `/api/me` | Return the signed-in default user profile |
| `GET` | `/api/channels` | List workspace channels (ensuring default channels exist) |
| `POST` | `/api/channels` | Create a new channel with optional description and unique slug (`201` / `409`) |
| `GET` | `/api/search?q=` | Search across meeting titles, participants, and transcript segments with snippets |
| `GET` | `/api/meetings` | List meetings (`q`, `participant`, `date`, `duration`, `source`, `channel`, `hosted`, `topic`, `sort`) |
| `POST` | `/api/meetings` | Create meeting from pasted `plaintext`, `vtt`, or `json` transcript and generate insights |
| `POST` | `/api/meetings/upload` | Create meeting from uploaded `.txt`, `.vtt`, or `.json` file (`multipart/form-data`, max 2 MB) |
| `GET` | `/api/meetings/{meeting_id}` | Fetch full meeting details, summary, key points, chapters, topics, action items, segments |
| `PATCH` | `/api/meetings/{meeting_id}` | Update title, language, channel, host, or participants (`409` if deleting active speaker) |
| `DELETE` | `/api/meetings/{meeting_id}` | Delete a meeting and cascade dependent records |
| `POST` | `/api/meetings/{meeting_id}/regenerate` | Regenerate AI insights (`400` on curated meetings; preserves edited/completed action items and valid persisted data on outage) |
| `GET` | `/api/meetings/{meeting_id}/export?format=md\|txt` | Download meeting summary, notes, chapters, action items, and transcript as `.md` or `.txt` |
| `POST` | `/api/meetings/{meeting_id}/action-items` | Create a manual action item (`is_user_edited=True`) |
| `PATCH` | `/api/action-items/{item_id}` | Update action item text, assignee, or completion status (`is_user_edited=True`) |
| `DELETE` | `/api/action-items/{item_id}` | Delete an action item |

---

## 7. Installation and Setup (Windows PowerShell)

### Prerequisites
- Python `3.12+` (verified on Python `3.14.6`)
- Node.js `20+` and `npm`

### 1. Backend Setup (`http://localhost:8000`)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env -ErrorAction SilentlyContinue
uvicorn app.main:app --reload --port 8000
```

Startup initializes `backend/data/app.db`, applies additive migrations, seeds 6 curated meetings if the database has no meetings, and runs a SQLite write probe.

### 2. Frontend Setup (`http://localhost:3000`)

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local -ErrorAction SilentlyContinue
npm run dev
```

Open `http://localhost:3000` in your browser (redirects to `/meetings`).

For backend architecture and endpoint details, see [backend/README.md](backend/README.md). For frontend details, see [frontend/README.md](frontend/README.md).

---

## 8. Environment Variables

### Backend (`backend/.env` — see `backend/.env.example`)

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `APP_NAME` | Optional | `Fireflies Clone API` | FastAPI OpenAPI title |
| `APP_ENV` | Optional | `development` | Runtime environment label |
| `DATABASE_URL` | Optional | `sqlite:///./data/app.db` | SQLite database URL (`:memory:` blocked outside tests) |
| `CORS_ORIGINS` | Optional | `http://localhost:3000,http://127.0.0.1:3000` | Comma-separated allowed CORS origins |
| `LLM_ENABLED` | Optional | `true` | Enable LLM pipeline (`false` uses deterministic heuristics only) |
| `GEMINI_API_KEY` | Optional* | `""` | Google Gemini API key (`GOOGLE_API_KEY` also read; *required for live Gemini generation, falls back deterministically when blank) |
| `GEMINI_MODEL` | Optional | `gemini-3.5-flash-lite` | Primary Gemini model identifier |
| `GEMINI_BASE_URL` | Optional | `https://generativelanguage.googleapis.com/v1beta` | Gemini API base URL |
| `LLM_TIMEOUT_SECONDS` | Optional | `30` | Request timeout for LLM calls (min `1.0`) |
| `LLM_MAX_RETRIES` | Optional | `1` | Bounded retry count (`0–3`; default router applies `max(cfg, 2)` with linear backoff) |
| `OLLAMA_BASE_URL` | Optional | `""` | Optional local Ollama server URL (`OLLAMA_HOST` also accepted; skipped if empty/unreachable) |
| `OLLAMA_MODEL` | Optional | `""` | Optional Ollama model name |
| `OLLAMA_CONNECT_TIMEOUT_SECONDS` | Optional | `1.5` | Fast connection timeout for Ollama availability probe |

### Frontend (`frontend/.env.local` — see `frontend/.env.example`)

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `API_URL` | **Required** | `http://localhost:8000` | FastAPI backend origin used by `next.config.ts` `/api/:path*` rewrites (must use `http`/`https` without trailing slash or path) |

Never commit `.env` or `.env.local` files containing API keys. Both are ignored by `.gitignore`.

---

## 9. Assumptions and Limitations

- **Single-User Demo Workspace:** Authentication is intentionally out of scope; requests run under the seeded owner `Alex Morgan` (`alex@example.com`).
- **Transcript-First Input (No Live STT):** Real speech-to-text and real-time meeting bots are out of scope; transcripts are seeded or created by pasting text or uploading `.txt`, `.vtt`, or `.json` files (2 MB limit).
- **Audio Availability:** Seeded and uploaded transcript meetings do not carry recorded media files (`audio_url = null`), so the player defaults to timeline scrubbing, segment stepping, chapter navigation, and transcript highlight synchronization (`Audio unavailable` mode). Full `<audio>` controls activate automatically when `audio_url` is set.
- **Placeholders:** Live Notetaker (`/notetaker`), Integrations (`/integrations`), team permission controls (`ShareDialog`), and multi-user Settings sections (`/settings`) are explicit UI placeholders.
- **LLM Dependency & Fallback:** Rich AI insight quality depends on configuring `GEMINI_API_KEY` (or a reachable local Ollama instance). When unavailable or if output fails grounding validation, deterministic extractive generation runs automatically without failing uploads; during regeneration on already LLM-backed meetings, temporary provider outages preserve existing persisted insights rather than overwriting them with fallback output.
- **Regeneration Outage Response:** On total LLM failure during `POST /api/meetings/{id}/regenerate` for an existing LLM meeting, existing persisted sections are kept intact and the endpoint returns HTTP `200` with unchanged data (provider errors are not exposed in the UI).

---

## 10. Testing

### Backend Automated Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
- **Latest verified result:** **83 passed, 0 failed** (using isolated temporary SQLite databases and mocked `httpx` LLM transports).
- Covers database initialization & idempotent seeding, parser & timestamp/gap rules, participant normalization & host/creator separation, channel creation, LLM provider routing & secret redaction, Phase 2 summaries & key points, Phase 3 action items & `is_user_edited` preservation, Phase 4 topics/chapters/structured notes & atomicity rollbacks, and legacy additive SQLite migrations.

### Frontend Lint & Production Build
```powershell
cd frontend
npm run lint
npm run build
```
- **Latest verified result:** Both `npm run lint` and `npm run build` exited with code `0` (TypeScript + ESLint + Next.js 16.5.1 production compilation).

---

## 11. Repository Structure

```text
fireflies-clone/
├── backend/
│   ├── app/
│   │   ├── models/                # SQLAlchemy 2.x ORM models (10 tables)
│   │   ├── routers/               # FastAPI routers (health, meta, meetings, action_items)
│   │   ├── schemas/               # Pydantic v2 request/response models
│   │   ├── services/
│   │   │   ├── llm/               # Base protocols, GeminiProvider, OllamaProvider, LLMRouter
│   │   │   ├── ai_insights_service.py  # Grounded AI Summary, Action Items, Topics/Chapters/Notes
│   │   │   ├── action_item_service.py  # Action-item CRUD + user-edit tracking
│   │   │   ├── exporter.py        # Markdown & TXT meeting exporters
│   │   │   ├── health_service.py  # DB connectivity check
│   │   │   ├── meeting_service.py # Meeting CRUD, filters, search, safe regeneration
│   │   │   ├── notes_builder.py   # Deterministic fallback heuristics
│   │   │   └── transcript_parser.py # Plaintext, VTT, JSON parser + metadata stripping
│   │   ├── utils/                 # Avatar colors, topic normalization, SQLite & env helpers
│   │   ├── config.py              # Environment settings loader
│   │   ├── database.py            # Engine, SessionLocal, additive migrations, init_db
│   │   ├── main.py                # FastAPI app & lifespan initialization
│   │   └── seed.py                # 6 curated demo meetings & default channels/user
│   ├── tests/                     # 83 automated Pytest tests
│   ├── .env.example
│   ├── README.md
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── app/                   # Next.js App Router pages (/meetings, /meetings/[id], /uploads, /notetaker, /integrations, /settings)
│   │   ├── components/            # meetings/, notepad/, shell/, providers/, ui/ (shadcn/ui)
│   │   ├── hooks/                 # TanStack Query hooks (meetings, action-items, meta, health)
│   │   ├── lib/                   # Participant deduplication, time/date helpers, cn utils
│   │   ├── services/              # Centralized Axios client (/api) and typed API services
│   │   └── types/                 # Shared TypeScript API interfaces
│   ├── next.config.ts             # /api/:path* rewrite proxy to API_URL
│   ├── .env.example
│   ├── README.md
│   └── package.json
├── .gitignore
└── README.md
