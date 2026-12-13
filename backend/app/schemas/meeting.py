from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.meta import ChannelRef


class ParticipantOut(BaseModel):
    id: int
    name: str
    email: str | None = None
    role: str
    avatar_color: str


class ParticipantSummaryOut(BaseModel):
    id: int
    name: str
    avatar_color: str


class ParticipantUpdateIn(BaseModel):
    id: int | None = None
    name: str = Field(..., min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=255)
    role: Literal["host", "guest"] = "guest"


class SummaryOut(BaseModel):
    overview: str
    notes: str
    source: str


class SummaryPointOut(BaseModel):
    id: int
    text: str
    position: int


class ChapterOut(BaseModel):
    id: int
    title: str
    start_ms: int
    end_ms: int | None = None
    body: str
    position: int


class TranscriptSegmentOut(BaseModel):
    id: int
    speaker_id: int | None
    speaker_label: str
    display_speaker: str
    avatar_color: str
    start_ms: int
    end_ms: int
    text: str
    position: int


class ActionItemOut(BaseModel):
    id: int
    text: str
    due_date: str | None = None
    due_date_text: str | None = None
    due_date_status: str | None = None
    commitment_status: str = "confirmed"
    source_segment_id: int | None = None
    source_start_ms: int | None = None
    completed: bool
    completed_at: datetime | None = None
    assignee_id: int | None = None
    assignee_label: str | None = None
    display_assignee: str | None = None
    position: int
    created_at: datetime


class MeetingListItem(BaseModel):
    id: int
    title: str
    started_at: datetime
    duration_seconds: int
    source: str
    channel: ChannelRef
    created_by: str
    host_name: str | None = None
    hosted_by_me: bool
    participants: list[ParticipantSummaryOut]
    overview_preview: str
    topics: list[str]


class MeetingDetail(BaseModel):
    id: int
    title: str
    started_at: datetime
    duration_seconds: int
    language: str
    source: str
    audio_url: str | None = None
    channel: ChannelRef
    created_by: str
    host_name: str | None = None
    hosted_by_me: bool
    participants: list[ParticipantOut]
    summary: SummaryOut
    key_points: list[SummaryPointOut]
    chapters: list[ChapterOut]
    topics: list[str]
    action_items: list[ActionItemOut]
    segments: list[TranscriptSegmentOut]
    created_at: datetime
    updated_at: datetime


class MeetingCreateIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    started_at: datetime | None = None
    channel_slug: str = "uploads"
    source: Literal["notetaker", "upload", "desktop", "extension"] = "upload"
    language: str = Field(default="en", min_length=2, max_length=16)
    host_name: str | None = Field(default=None, max_length=120)
    participants: list[str] = Field(default_factory=list)
    transcript_format: Literal["plaintext", "vtt", "json"] = "plaintext"
    transcript: str


class MeetingPatchIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    language: str | None = Field(default=None, min_length=2, max_length=16)
    channel_slug: str | None = None
    host_name: str | None = Field(default=None, max_length=120)
    participants: list[ParticipantUpdateIn] | None = None


class DeleteResponse(BaseModel):
    deleted: bool = True
    id: int
