# Frontend — Next.js Workspace

Independent TypeScript frontend built with Next.js App Router, Tailwind CSS, shadcn/ui, Lucide React, Axios, TanStack Query, React Hook Form, Zod, and Sonner.

## Folder Structure

```text
frontend/
├── src/
│   ├── app/                   # App Router pages, layout, global styles
│   ├── components/            # UI components, providers, shadcn/ui primitives
│   ├── hooks/                 # Custom React & TanStack Query hooks
│   ├── services/              # Axios client and typed API service modules
│   ├── types/                 # Shared TypeScript interfaces
│   └── lib/                   # Utility helpers (cn, etc.)
├── components.json            # shadcn/ui configuration
├── next.config.ts             # Next.js configuration & /api proxy rewrites
└── .env.example               # Example environment configuration
```

## Environment Variables

Copy `.env.example` to `.env.local` inside `frontend/`:

| Variable | Default | Description |
| --- | --- | --- |
| `API_URL` | `http://localhost:8000` | Backend FastAPI origin used by Next.js `/api/:path*` rewrites (required, no trailing slash or path) |

## Setup & Run Locally (Windows PowerShell)

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local -ErrorAction SilentlyContinue
npm run dev
```

Open `http://localhost:3000`. All browser API requests target relative `/api/...`, which Next.js proxies to `API_URL`.

## Lint & Production Build

```powershell
cd frontend
npm run lint
npm run build
```
