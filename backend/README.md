# Backend — FastAPI & SQLite

Independent Python backend built with FastAPI, SQLAlchemy 2.x, Pydantic, and SQLite.

## Folder Structure

```text
backend/
├── app/
│   ├── config.py              # Environment configuration loader
│   ├── database.py            # SQLAlchemy engine, SessionLocal, Base, init_db
│   ├── main.py                # FastAPI application, lifespan, CORS middleware
│   ├── models/                # SQLAlchemy ORM models
│   ├── schemas/               # Pydantic request/response schemas
│   ├── routers/               # API route handlers (health, etc.)
│   ├── services/              # Business logic & DB health services
│   └── utils/                 # Environment & SQLite path validation helpers
├── tests/                     # Pytest test suite
├── data/                      # Local SQLite database directory (gitignored)
├── .env.example               # Example environment configuration
└── requirements.txt           # Python dependencies
```

## Environment Variables

Copy `.env.example` to `.env` inside `backend/`:

| Variable | Default | Description |
| --- | --- | --- |
| `APP_NAME` | `Fireflies Clone API` | FastAPI application title |
| `APP_ENV` | `development` | Runtime environment label |
| `DATABASE_URL` | `sqlite:///./data/app.db` | SQLite file URL (parent directory is auto-created; `:memory:` is rejected outside tests) |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Comma-separated allowed browser origins |

## Setup & Run Locally (Windows PowerShell)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env -ErrorAction SilentlyContinue
uvicorn app.main:app --reload --port 8000
```

Startup automatically creates `backend/data/app.db`, initializes all SQLAlchemy tables, and runs a SQLite write probe.

## Health Endpoints

- `GET http://localhost:8000/health`
- `GET http://localhost:8000/api/health`

## Running Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
