from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import Settings
from app.schemas.health import HealthResponse


def check_health(db: Session, settings: Settings) -> HealthResponse:
    """Verify database connectivity and return service health metadata."""
    db.execute(text("SELECT 1"))
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        environment=settings.app_env,
        database="connected",
    )
