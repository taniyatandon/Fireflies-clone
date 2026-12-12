# Fireflies Clone — Post-Meeting Workspace

Initial full-stack project setup for a Fireflies-style post-meeting workspace, structured as independent Next.js and FastAPI applications.

## Repository Structure

```text
fireflies-clone/
├── frontend/          # Next.js (App Router, TypeScript, Tailwind CSS, shadcn/ui)
├── backend/           # FastAPI, SQLAlchemy 2.x, SQLite, Pydantic
├── PROJECT_PLAN.md    # Architecture and implementation plan
├── README.md          # Root overview and quick-start guide
└── .gitignore         # Ignores venvs, node_modules, SQLite data, build outputs, and env files
```

## Tech Stack

- **Frontend:** Next.js, TypeScript, App Router, Tailwind CSS, shadcn/ui, Lucide React, Axios, TanStack Query, React Hook Form, Zod, Sonner
- **Backend:** Python, FastAPI, SQLAlchemy, SQLite, Pydantic, Uvicorn

## Development Guides

Each application is configured independently. See the dedicated instructions for each:

- [Backend Development Guide](backend/README.md)
- [Frontend Development Guide](frontend/README.md)

## Quick Start (Local Development)

Run the backend and frontend in separate terminals:

1. **Backend (`http://localhost:8000`):**
   ```powershell
   cd backend
   .\.venv\Scripts\Activate.ps1
   uvicorn app.main:app --reload --port 8000
   ```

2. **Frontend (`http://localhost:3000`):**
   ```powershell
   cd frontend
   npm run dev
   ```

The frontend proxies `/api/*` requests to `API_URL` (`http://localhost:8000` by default) via `next.config.ts` rewrites. Visit `http://localhost:3000` to verify live API and SQLite connectivity.
