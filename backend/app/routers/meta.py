from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.meeting import Channel, User
from app.schemas.meta import ChannelOut, SearchHit, UserOut
from app.seed import DEFAULT_USER_EMAIL, ensure_default_user_and_channels
from app.services.meeting_service import search_meetings

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/me", response_model=UserOut)
def get_me(db: Session = Depends(get_db)) -> UserOut:
    user = db.scalar(select(User).where(User.email == DEFAULT_USER_EMAIL))
    if user is None:
        user, _ = ensure_default_user_and_channels(db)
        db.commit()
        db.refresh(user)
    return UserOut(
        id=user.id,
        name=user.name,
        email=user.email,
        job_title=user.job_title,
        avatar_color=user.avatar_color,
        created_at=user.created_at,
    )


@router.get("/channels", response_model=list[ChannelOut])
def get_channels(db: Session = Depends(get_db)) -> list[ChannelOut]:
    ensure_default_user_and_channels(db)
    db.commit()
    channels = db.scalars(select(Channel).order_by(Channel.id.asc())).all()
    return [
        ChannelOut(id=ch.id, name=ch.name, slug=ch.slug, visibility=ch.visibility)
        for ch in channels
    ]


@router.get("/search", response_model=list[SearchHit])
def search(
    q: str = Query(default=""),
    db: Session = Depends(get_db),
) -> list[SearchHit]:
    return search_meetings(db, q)
