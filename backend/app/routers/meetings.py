from datetime import datetime
import json
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.meeting import (
    DeleteResponse,
    MeetingCreateIn,
    MeetingDetail,
    MeetingListItem,
    MeetingPatchIn,
)
from app.services.meeting_service import (
    create_meeting_from_json_payload,
    create_meeting_from_transcript,
    delete_meeting,
    export_meeting,
    get_meeting_detail,
    list_meetings,
    patch_meeting,
    regenerate_meeting_notes,
)
from app.services.transcript_parser import (
    MAX_TRANSCRIPT_BYTES,
    TranscriptValidationError,
    infer_format_from_filename,
)

router = APIRouter(prefix="/api/meetings", tags=["meetings"])


def _parse_participants_field(raw: str | None) -> list[str]:
    if not raw or not raw.strip():
        return []
    stripped = raw.strip()
    if stripped.startswith("["):
        try:
            loaded = json.loads(stripped)
            if isinstance(loaded, list):
                return [str(item).strip() for item in loaded if str(item).strip()]
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Participants must be a valid JSON list or comma-separated names.",
            ) from exc
    return [part.strip() for part in stripped.split(",") if part.strip()]


@router.get("", response_model=list[MeetingListItem])
def list_meetings_endpoint(
    q: str | None = Query(default=None),
    participant: str | None = Query(default=None),
    date: str | None = Query(default=None),
    duration: str | None = Query(default=None),
    source: str | None = Query(default=None),
    channel: str | None = Query(default=None),
    hosted: str | None = Query(default=None),
    topic: str | None = Query(default=None),
    sort: str = Query(default="newest"),
    db: Session = Depends(get_db),
) -> list[MeetingListItem]:
    return list_meetings(
        db,
        q=q,
        participant=participant,
        date=date,
        duration=duration,
        source=source,
        channel=channel,
        hosted=hosted,
        topic=topic,
        sort=sort,
    )


@router.post("", response_model=MeetingDetail, status_code=status.HTTP_201_CREATED)
def create_meeting_endpoint(
    payload: MeetingCreateIn,
    db: Session = Depends(get_db),
) -> MeetingDetail:
    return create_meeting_from_json_payload(db, payload)


@router.post("/upload", response_model=MeetingDetail, status_code=status.HTTP_201_CREATED)
async def upload_meeting_endpoint(
    title: str = Form(...),
    started_at: datetime | None = Form(default=None),
    channel_slug: str = Form(default="uploads"),
    source: Literal["notetaker", "upload", "desktop", "extension"] = Form(default="upload"),
    language: str = Form(default="en"),
    host_name: str | None = Form(default=None),
    participants: str = Form(default="[]"),
    transcript_format: str | None = Form(default=None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> MeetingDetail:
    try:
        inferred_format = infer_format_from_filename(file.filename, transcript_format)
    except TranscriptValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    raw_bytes = await file.read(MAX_TRANSCRIPT_BYTES + 1)
    if len(raw_bytes) > MAX_TRANSCRIPT_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This transcript is larger than 2 MB.",
        )

    try:
        transcript_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Transcript file must be UTF-8 encoded text.",
        ) from exc

    participant_names = _parse_participants_field(participants)
    return create_meeting_from_transcript(
        db,
        title=title,
        started_at=started_at,
        channel_slug=channel_slug,
        source=source,
        language=language,
        host_name=host_name,
        participant_names=participant_names,
        transcript_text=transcript_text,
        transcript_format=inferred_format,
        raw_byte_size=len(raw_bytes),
    )


@router.get("/{meeting_id}", response_model=MeetingDetail)
def get_meeting_endpoint(
    meeting_id: int,
    db: Session = Depends(get_db),
) -> MeetingDetail:
    return get_meeting_detail(db, meeting_id)


@router.patch("/{meeting_id}", response_model=MeetingDetail)
def patch_meeting_endpoint(
    meeting_id: int,
    payload: MeetingPatchIn,
    db: Session = Depends(get_db),
) -> MeetingDetail:
    return patch_meeting(db, meeting_id, payload)


@router.delete("/{meeting_id}", response_model=DeleteResponse)
def delete_meeting_endpoint(
    meeting_id: int,
    db: Session = Depends(get_db),
) -> DeleteResponse:
    return delete_meeting(db, meeting_id)


@router.post("/{meeting_id}/regenerate", response_model=MeetingDetail)
def regenerate_meeting_endpoint(
    meeting_id: int,
    db: Session = Depends(get_db),
) -> MeetingDetail:
    return regenerate_meeting_notes(db, meeting_id)


@router.get("/{meeting_id}/export")
def export_meeting_endpoint(
    meeting_id: int,
    format: str = Query(default="md"),
    db: Session = Depends(get_db),
) -> Response:
    filename, media_type, content = export_meeting(db, meeting_id, format)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
