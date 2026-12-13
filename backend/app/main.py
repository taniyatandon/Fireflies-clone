from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import SessionLocal, init_db
from app.routers import action_items_router, health_router, meetings_router, meta_router
from app.seed import seed_database
from app.services.meeting_service import sync_missing_transcript_participants

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def create_app(*, init_db_on_startup: bool = True) -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        """Initialize SQLite schema, verify connectivity, and seed curated meetings if empty."""
        if init_db_on_startup:
            init_db()
            with SessionLocal() as db:
                seed_database(db)
                sync_missing_transcript_participants(db)
        yield

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health_router)
    app.include_router(meta_router)
    app.include_router(meetings_router)
    app.include_router(action_items_router)
    return app


app = create_app()
