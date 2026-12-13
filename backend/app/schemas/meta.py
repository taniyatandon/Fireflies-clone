from datetime import datetime
from pydantic import BaseModel, Field


class UserOut(BaseModel):
    id: int
    name: str
    email: str
    job_title: str
    avatar_color: str
    created_at: datetime


class ChannelOut(BaseModel):
    id: int
    name: str
    slug: str
    visibility: str
    description: str | None = None


class ChannelCreateIn(BaseModel):
    name: str = Field(..., max_length=80)
    description: str | None = Field(default=None, max_length=280)


class ChannelRef(BaseModel):
    slug: str
    name: str


class SearchSnippet(BaseModel):
    segment_id: int
    start_ms: int
    speaker_label: str
    text: str


class SearchHit(BaseModel):
    id: int
    title: str
    started_at: datetime
    duration_seconds: int
    source: str
    channel: ChannelRef
    created_by: str
    host_name: str | None = None
    hosted_by_me: bool
    overview_preview: str
    topics: list[str]
    match_type: str
    snippet: SearchSnippet | None = None
