import re

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.meeting import Channel, User
from app.schemas.meta import ChannelCreateIn, ChannelOut, SearchHit, UserOut
from app.seed import DEFAULT_USER_EMAIL, ensure_default_user_and_channels
from app.services.meeting_service import search_meetings

router = APIRouter(prefix="/api", tags=["meta"])


def _channel_to_out(channel: Channel) -> ChannelOut:
    return ChannelOut(
        id=channel.id,
        name=channel.name,
        slug=channel.slug,
        visibility=channel.visibility,
        description=channel.description,
    )


def _generate_unique_channel_slug(db: Session, name: str) -> str:
    base_slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "channel"
    if base_slug == "all":
        base_slug = "channel-all"
    base_slug = base_slug[:80].rstrip("-") or "channel"

    existing_slugs = set(db.scalars(select(Channel.slug)).all())
    if base_slug not in existing_slugs:
        return base_slug

    suffix = 2
    while True:
        suffix_str = f"-{suffix}"
        candidate = f"{base_slug[: 80 - len(suffix_str)].rstrip('-')}{suffix_str}"
        if candidate not in existing_slugs:
            return candidate
        suffix += 1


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
    return [_channel_to_out(ch) for ch in channels]


@router.post("/channels", response_model=ChannelOut, status_code=status.HTTP_201_CREATED)
def create_channel(payload: ChannelCreateIn, db: Session = Depends(get_db)) -> ChannelOut:
    """Create a new workspace channel with a unique name and URL-safe slug."""
    cleaned_name = " ".join(payload.name.strip().split())
    if not cleaned_name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Channel name is required.")

    cleaned_description = payload.description.strip() if payload.description else None
    if cleaned_description == "":
        cleaned_description = None

    ensure_default_user_and_channels(db)

    existing = db.scalar(
        select(Channel).where(func.lower(func.trim(Channel.name)) == cleaned_name.lower())
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f'Channel "{existing.name}" already exists.',
        )

    slug = _generate_unique_channel_slug(db, cleaned_name)
    channel = Channel(
        name=cleaned_name,
        slug=slug,
        visibility="public",
        description=cleaned_description,
    )
    try:
        db.add(channel)
        db.commit()
        db.refresh(channel)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A channel with this name or slug already exists.",
        ) from exc

    return _channel_to_out(channel)


@router.get("/search", response_model=list[SearchHit])
def search(
    q: str = Query(default=""),
    db: Session = Depends(get_db),
) -> list[SearchHit]:
    return search_meetings(db, q)
