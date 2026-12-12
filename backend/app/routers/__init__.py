from app.routers.action_items import router as action_items_router
from app.routers.health import router as health_router
from app.routers.meetings import router as meetings_router
from app.routers.meta import router as meta_router

__all__ = [
    "action_items_router",
    "health_router",
    "meetings_router",
    "meta_router",
]
