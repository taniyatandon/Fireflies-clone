from datetime import datetime, timedelta, timezone
import math
import re

from fastapi import HTTPException, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.meeting import (
    ActionItem,
    Channel,
    Chapter,
    Meeting,
    Participant,
    Summary,
    SummaryPoint,
    Topic,
    TranscriptSegment,
    User,
)
from app.schemas.meeting import (
    ActionItemOut,
    ChapterOut,
    DeleteResponse,
    MeetingCreateIn,
    MeetingDetail,
    MeetingListItem,
    MeetingPatchIn,
    ParticipantOut,
    ParticipantSummaryOut,
    SummaryOut,
    SummaryPointOut,
    TranscriptSegmentOut,
)
from app.schemas.meta import ChannelRef, SearchHit, SearchSnippet
from app.seed import DEFAULT_USER_EMAIL, ensure_default_user_and_channels
from app.services.exporter import export_meeting_markdown, export_meeting_text
from app.services.notes_builder import build_extractive_notes
from app.services.transcript_parser import TranscriptValidationError, parse_transcript
from app.utils.colors import avatar_color_for_name, display_topic, normalize_topic

_VALID_DATE_FILTERS = {"any", "today", "7d", "14d", "30d"}
_VALID_DURATIONS = {"lt15", "15-30", "30-60", "60-90", "gt90"}
_VALID_HOSTED = {"me", "shared"}
_VALID_SORTS = {"newest", "oldest"}


def _to_utc_naive(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _meeting_detail_options():
    return (
        selectinload(Meeting.owner),
        selectinload(Meeting.channel),
        selectinload(Meeting.participants),
        selectinload(Meeting.summary),
        selectinload(Meeting.summary_points),
        selectinload(Meeting.chapters),
        selectinload(Meeting.topics),
        selectinload(Meeting.action_items).selectinload(ActionItem.assignee),
        selectinload(Meeting.segments).selectinload(TranscriptSegment.speaker),
    )


def _host_info(meeting: Meeting) -> tuple[str, bool]:
    host = next((p for p in meeting.participants if p.role == "host"), None)
    if host is not None:
        return host.name, host.name.strip().lower() == meeting.owner.name.strip().lower()
    return meeting.owner.name, True


def _overview_preview(overview: str, limit: int = 140) -> str:
    cleaned = " ".join(overview.strip().split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."


def _to_list_item(meeting: Meeting) -> MeetingListItem:
    host_name, hosted_by_me = _host_info(meeting)
    overview = meeting.summary.overview if meeting.summary else ""
    return MeetingListItem(
        id=meeting.id,
        title=meeting.title,
        started_at=meeting.started_at,
        duration_seconds=meeting.duration_seconds,
        source=meeting.source,
        channel=ChannelRef(slug=meeting.channel.slug, name=meeting.channel.name),
        host_name=host_name,
        hosted_by_me=hosted_by_me,
        participants=[
            ParticipantSummaryOut(id=p.id, name=p.name, avatar_color=p.avatar_color)
            for p in meeting.participants
        ],
        overview_preview=_overview_preview(overview),
        topics=[display_topic(t.label) for t in meeting.topics],
    )


def _to_action_item_out(item: ActionItem) -> ActionItemOut:
    display_assignee = item.assignee.name if item.assignee is not None else item.assignee_label
    return ActionItemOut(
        id=item.id,
        text=item.text,
        completed=item.completed,
        completed_at=item.completed_at,
        assignee_id=item.assignee_id,
        assignee_label=item.assignee_label,
        display_assignee=display_assignee,
        position=item.position,
        created_at=item.created_at,
    )


def _to_detail(meeting: Meeting) -> MeetingDetail:
    host_name, hosted_by_me = _host_info(meeting)
    summary_obj = meeting.summary or Summary(overview="", notes="", source="extractive", template="general")
    return MeetingDetail(
        id=meeting.id,
        title=meeting.title,
        started_at=meeting.started_at,
        duration_seconds=meeting.duration_seconds,
        language=meeting.language,
        source=meeting.source,
        audio_url=meeting.audio_url,
        channel=ChannelRef(slug=meeting.channel.slug, name=meeting.channel.name),
        host_name=host_name,
        hosted_by_me=hosted_by_me,
        participants=[
            ParticipantOut(
                id=p.id,
                name=p.name,
                email=p.email,
                role=p.role,
                avatar_color=p.avatar_color,
            )
            for p in meeting.participants
        ],
        summary=SummaryOut(
            overview=summary_obj.overview,
            notes=summary_obj.notes,
            source=summary_obj.source,
        ),
        key_points=[
            SummaryPointOut(id=kp.id, text=kp.text, position=kp.position)
            for kp in meeting.summary_points
        ],
        chapters=[
            ChapterOut(
                id=ch.id,
                title=ch.title,
                start_ms=ch.start_ms,
                body=ch.body,
                position=ch.position,
            )
            for ch in meeting.chapters
        ],
        topics=[display_topic(t.label) for t in meeting.topics],
        action_items=[_to_action_item_out(item) for item in meeting.action_items],
        segments=[
            TranscriptSegmentOut(
                id=seg.id,
                speaker_id=seg.speaker_id,
                speaker_label=seg.speaker_label,
                display_speaker=seg.speaker.name if seg.speaker is not None else seg.speaker_label,
                avatar_color=(
                    seg.speaker.avatar_color
                    if seg.speaker is not None
                    else avatar_color_for_name(seg.speaker_label)
                ),
                start_ms=seg.start_ms,
                end_ms=seg.end_ms,
                text=seg.text,
                position=seg.position,
            )
            for seg in meeting.segments
        ],
        created_at=meeting.created_at,
        updated_at=meeting.updated_at,
    )


def _load_meeting_or_404(db: Session, meeting_id: int) -> Meeting:
    stmt = select(Meeting).where(Meeting.id == meeting_id).options(*_meeting_detail_options())
    meeting = db.scalar(stmt)
    if meeting is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meeting not found.")
    return meeting


def _apply_filters(
    stmt,
    *,
    owner_name: str,
    q: str | None = None,
    participant: str | None = None,
    date: str | None = None,
    duration: str | None = None,
    source: str | None = None,
    channel: str | None = None,
    hosted: str | None = None,
    topic: str | None = None,
):
    if q and q.strip():
        needle = f"%{q.strip().lower()}%"
        participant_match = select(Participant.id).where(
            Participant.meeting_id == Meeting.id,
            func.lower(Participant.name).like(needle),
        )
        segment_match = select(TranscriptSegment.id).where(
            TranscriptSegment.meeting_id == Meeting.id,
            or_(
                func.lower(TranscriptSegment.text).like(needle),
                func.lower(TranscriptSegment.speaker_label).like(needle),
            ),
        )
        stmt = stmt.where(
            or_(
                func.lower(Meeting.title).like(needle),
                participant_match.exists(),
                segment_match.exists(),
            )
        )

    if participant and participant.strip():
        p_norm = participant.strip().lower()
        p_exists = select(Participant.id).where(
            Participant.meeting_id == Meeting.id,
            func.lower(func.trim(Participant.name)) == p_norm,
        )
        stmt = stmt.where(p_exists.exists())

    if date and date.strip():
        d_val = date.strip().lower()
        if d_val not in _VALID_DATE_FILTERS:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid date filter.")
        now = _utc_now_naive()
        if d_val == "today":
            cutoff = now.replace(hour=0, minute=0, second=0, microsecond=0)
            stmt = stmt.where(Meeting.started_at >= cutoff)
        elif d_val == "7d":
            stmt = stmt.where(Meeting.started_at >= now - timedelta(days=7))
        elif d_val == "14d":
            stmt = stmt.where(Meeting.started_at >= now - timedelta(days=14))
        elif d_val == "30d":
            stmt = stmt.where(Meeting.started_at >= now - timedelta(days=30))

    if duration and duration.strip():
        dur = duration.strip().lower()
        if dur not in _VALID_DURATIONS:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid duration filter.")
        if dur == "lt15":
            stmt = stmt.where(Meeting.duration_seconds < 900)
        elif dur == "15-30":
            stmt = stmt.where(Meeting.duration_seconds >= 900, Meeting.duration_seconds < 1800)
        elif dur == "30-60":
            stmt = stmt.where(Meeting.duration_seconds >= 1800, Meeting.duration_seconds < 3600)
        elif dur == "60-90":
            stmt = stmt.where(Meeting.duration_seconds >= 3600, Meeting.duration_seconds < 5400)
        elif dur == "gt90":
            stmt = stmt.where(Meeting.duration_seconds >= 5400)

    if source and source.strip():
        stmt = stmt.where(func.lower(Meeting.source) == source.strip().lower())

    if channel and channel.strip():
        stmt = stmt.where(
            Meeting.channel.has(func.lower(Channel.slug) == channel.strip().lower())
        )

    if hosted and hosted.strip():
        h_val = hosted.strip().lower()
        if h_val not in _VALID_HOSTED:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid hosted filter.")
        me_host_exists = select(Participant.id).where(
            Participant.meeting_id == Meeting.id,
            Participant.role == "host",
            func.lower(func.trim(Participant.name)) == owner_name.strip().lower(),
        )
        if h_val == "me":
            stmt = stmt.where(me_host_exists.exists())
        else:
            stmt = stmt.where(~me_host_exists.exists())

    if topic and topic.strip():
        norm_topic = normalize_topic(topic)
        topic_exists = select(Topic.id).where(
            Topic.meeting_id == Meeting.id,
            Topic.label == norm_topic,
        )
        stmt = stmt.where(topic_exists.exists())

    return stmt


def list_meetings(
    db: Session,
    *,
    q: str | None = None,
    participant: str | None = None,
    date: str | None = None,
    duration: str | None = None,
    source: str | None = None,
    channel: str | None = None,
    hosted: str | None = None,
    topic: str | None = None,
    sort: str = "newest",
) -> list[MeetingListItem]:
    owner = db.scalar(select(User).where(User.email == DEFAULT_USER_EMAIL))
    if owner is None:
        owner, _ = ensure_default_user_and_channels(db)
        db.commit()

    sort_val = (sort or "newest").strip().lower()
    if sort_val not in _VALID_SORTS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid sort parameter.")

    stmt = select(Meeting).options(
        selectinload(Meeting.owner),
        selectinload(Meeting.channel),
        selectinload(Meeting.participants),
        selectinload(Meeting.summary),
        selectinload(Meeting.topics),
    )

    stmt = _apply_filters(
        stmt,
        owner_name=owner.name,
        q=q,
        participant=participant,
        date=date,
        duration=duration,
        source=source,
        channel=channel,
        hosted=hosted,
        topic=topic,
    )

    if sort_val == "oldest":
        stmt = stmt.order_by(Meeting.started_at.asc(), Meeting.id.asc())
    else:
        stmt = stmt.order_by(Meeting.started_at.desc(), Meeting.id.desc())

    meetings = db.scalars(stmt.limit(100)).all()
    return [_to_list_item(m) for m in meetings]


def search_meetings(db: Session, q: str) -> list[SearchHit]:
    cleaned = q.strip()
    if not cleaned:
        return []

    owner = db.scalar(select(User).where(User.email == DEFAULT_USER_EMAIL))
    if owner is None:
        owner, _ = ensure_default_user_and_channels(db)
        db.commit()

    stmt = (
        select(Meeting)
        .options(
            selectinload(Meeting.owner),
            selectinload(Meeting.channel),
            selectinload(Meeting.participants),
            selectinload(Meeting.summary),
            selectinload(Meeting.topics),
            selectinload(Meeting.segments).selectinload(TranscriptSegment.speaker),
        )
    )
    stmt = _apply_filters(stmt, owner_name=owner.name, q=cleaned)
    stmt = stmt.order_by(Meeting.started_at.desc(), Meeting.id.desc()).limit(100)
    meetings = db.scalars(stmt).all()

    needle = cleaned.lower()
    hits: list[SearchHit] = []
    for meeting in meetings:
        host_name, hosted_by_me = _host_info(meeting)
        overview = meeting.summary.overview if meeting.summary else ""

        title_hit = needle in meeting.title.lower()
        participant_hit = any(needle in p.name.lower() for p in meeting.participants)

        matching_seg = next(
            (
                seg
                for seg in meeting.segments
                if needle in seg.text.lower() or needle in seg.speaker_label.lower()
            ),
            None,
        )

        if title_hit:
            match_type = "title"
            snippet = None
        elif participant_hit:
            match_type = "participant"
            snippet = None
        elif matching_seg is not None:
            match_type = "transcript"
            speaker = matching_seg.speaker.name if matching_seg.speaker else matching_seg.speaker_label
            snippet = SearchSnippet(
                segment_id=matching_seg.id,
                start_ms=matching_seg.start_ms,
                speaker_label=speaker,
                text=matching_seg.text.strip(),
            )
        else:
            continue

        hits.append(
            SearchHit(
                id=meeting.id,
                title=meeting.title,
                started_at=meeting.started_at,
                duration_seconds=meeting.duration_seconds,
                source=meeting.source,
                channel=ChannelRef(slug=meeting.channel.slug, name=meeting.channel.name),
                host_name=host_name,
                hosted_by_me=hosted_by_me,
                overview_preview=_overview_preview(overview),
                topics=[display_topic(t.label) for t in meeting.topics],
                match_type=match_type,
                snippet=snippet,
            )
        )

    return hits


def get_meeting_detail(db: Session, meeting_id: int) -> MeetingDetail:
    meeting = _load_meeting_or_404(db, meeting_id)
    return _to_detail(meeting)


def _persist_extractive_notes(db: Session, meeting: Meeting, *, replace_action_items: bool) -> None:
    notes = build_extractive_notes(meeting.segments)

    if meeting.summary is None:
        db.add(
            Summary(
                meeting_id=meeting.id,
                overview=notes.overview,
                notes=notes.notes,
                source="extractive",
                template="general",
            )
        )
    else:
        meeting.summary.overview = notes.overview
        meeting.summary.notes = notes.notes
        meeting.summary.source = "extractive"

    db.execute(delete(SummaryPoint).where(SummaryPoint.meeting_id == meeting.id))
    db.execute(delete(Chapter).where(Chapter.meeting_id == meeting.id))
    db.execute(delete(Topic).where(Topic.meeting_id == meeting.id))

    for pos, text_val in enumerate(notes.key_points):
        db.add(SummaryPoint(meeting_id=meeting.id, text=text_val, position=pos))

    for ch in notes.chapters:
        db.add(
            Chapter(
                meeting_id=meeting.id,
                title=ch.title,
                start_ms=ch.start_ms,
                body=ch.body,
                position=ch.position,
            )
        )

    for pos, label in enumerate(notes.topics):
        db.add(Topic(meeting_id=meeting.id, label=label, position=pos))

    if replace_action_items:
        db.execute(delete(ActionItem).where(ActionItem.meeting_id == meeting.id))
        for item in notes.action_items:
            db.add(
                ActionItem(
                    meeting_id=meeting.id,
                    assignee_id=item.assignee_id,
                    assignee_label=item.assignee_label,
                    text=item.text,
                    completed=False,
                    position=item.position,
                )
            )


def create_meeting_from_transcript(
    db: Session,
    *,
    title: str,
    started_at: datetime | None,
    channel_slug: str,
    source: str,
    language: str,
    participant_names: list[str],
    transcript_text: str,
    transcript_format: str,
    raw_byte_size: int | None = None,
) -> MeetingDetail:
    cleaned_title = title.strip()
    if not cleaned_title:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Title is required.")

    try:
        parsed_cues = parse_transcript(
            transcript_text,
            transcript_format,
            raw_byte_size=raw_byte_size,
        )
    except TranscriptValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    owner, channels_by_slug = ensure_default_user_and_channels(db)
    channel = channels_by_slug.get(channel_slug.strip().lower())
    if channel is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown channel slug.")

    effective_started_at = _to_utc_naive(started_at) if started_at else _utc_now_naive()
    duration_seconds = math.ceil(parsed_cues[-1].end_ms / 1000)

    try:
        meeting = Meeting(
            owner_id=owner.id,
            channel_id=channel.id,
            title=cleaned_title,
            started_at=effective_started_at,
            duration_seconds=duration_seconds,
            language=language.strip() or "en",
            source=source.strip().lower() or "upload",
        )
        db.add(meeting)
        db.flush()

        deduped_names: list[str] = []
        seen_names: set[str] = set()
        for raw_name in participant_names:
            cleaned = " ".join(raw_name.strip().split())
            if cleaned and cleaned.lower() not in seen_names:
                seen_names.add(cleaned.lower())
                deduped_names.append(cleaned)

        has_owner_name = owner.name.strip().lower() in seen_names
        participants_by_lower: dict[str, Participant] = {}
        for idx, name in enumerate(deduped_names):
            is_host = (
                name.lower() == owner.name.strip().lower()
                if has_owner_name
                else idx == 0
            )
            participant = Participant(
                meeting_id=meeting.id,
                name=name,
                role="host" if is_host else "guest",
                avatar_color=avatar_color_for_name(name),
            )
            db.add(participant)
            db.flush()
            participants_by_lower[name.lower()] = participant

        created_segments: list[TranscriptSegment] = []
        for cue in parsed_cues:
            matched = participants_by_lower.get(cue.speaker_label.strip().lower())
            seg = TranscriptSegment(
                meeting_id=meeting.id,
                speaker_id=matched.id if matched is not None else None,
                speaker_label=matched.name if matched is not None else cue.speaker_label,
                start_ms=cue.start_ms,
                end_ms=cue.end_ms,
                text=cue.text,
                position=cue.position,
            )
            db.add(seg)
            created_segments.append(seg)

        db.flush()
        db.refresh(meeting, attribute_names=["segments"])
        _persist_extractive_notes(db, meeting, replace_action_items=True)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    return _to_detail(_load_meeting_or_404(db, meeting.id))


def create_meeting_from_json_payload(db: Session, payload: MeetingCreateIn) -> MeetingDetail:
    return create_meeting_from_transcript(
        db,
        title=payload.title,
        started_at=payload.started_at,
        channel_slug=payload.channel_slug,
        source=payload.source,
        language=payload.language,
        participant_names=payload.participants,
        transcript_text=payload.transcript,
        transcript_format=payload.transcript_format,
    )


def patch_meeting(db: Session, meeting_id: int, payload: MeetingPatchIn) -> MeetingDetail:
    meeting = _load_meeting_or_404(db, meeting_id)

    try:
        if payload.title is not None:
            cleaned_title = payload.title.strip()
            if not cleaned_title:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Title cannot be empty.")
            meeting.title = cleaned_title

        if payload.language is not None:
            cleaned_lang = payload.language.strip()
            if cleaned_lang:
                meeting.language = cleaned_lang

        if payload.channel_slug is not None:
            channel = db.scalar(
                select(Channel).where(func.lower(Channel.slug) == payload.channel_slug.strip().lower())
            )
            if channel is None:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown channel slug.")
            meeting.channel_id = channel.id

        if payload.participants is not None:
            existing_by_id = {p.id: p for p in meeting.participants}
            kept_ids: set[int] = set()

            for entry in payload.participants:
                cleaned_name = " ".join(entry.name.strip().split())
                if not cleaned_name:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Participant name cannot be empty.",
                    )

                if entry.id is not None:
                    existing = existing_by_id.get(entry.id)
                    if existing is None:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Participant {entry.id} does not belong to this meeting.",
                        )
                    kept_ids.add(existing.id)
                    name_changed = existing.name != cleaned_name
                    existing.name = cleaned_name
                    existing.email = entry.email.strip() if entry.email else None
                    existing.role = entry.role
                    existing.avatar_color = avatar_color_for_name(cleaned_name)

                    if name_changed:
                        for seg in meeting.segments:
                            if seg.speaker_id == existing.id:
                                seg.speaker_label = cleaned_name
                        for item in meeting.action_items:
                            if item.assignee_id == existing.id:
                                item.assignee_label = cleaned_name
                else:
                    db.add(
                        Participant(
                            meeting_id=meeting.id,
                            name=cleaned_name,
                            email=entry.email.strip() if entry.email else None,
                            role=entry.role,
                            avatar_color=avatar_color_for_name(cleaned_name),
                        )
                    )

            for participant_id, existing in existing_by_id.items():
                if participant_id in kept_ids:
                    continue

                has_segments = db.scalar(
                    select(func.count(TranscriptSegment.id)).where(
                        TranscriptSegment.meeting_id == meeting.id,
                        TranscriptSegment.speaker_id == participant_id,
                    )
                )
                if has_segments and has_segments > 0:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Cannot remove {existing.name} because they still have transcript segments.",
                    )

                for item in meeting.action_items:
                    if item.assignee_id == participant_id:
                        item.assignee_label = item.assignee_label or existing.name
                        item.assignee_id = None

                db.flush()
                db.delete(existing)

        meeting.updated_at = _utc_now_naive()
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    return _to_detail(_load_meeting_or_404(db, meeting_id))


def delete_meeting(db: Session, meeting_id: int) -> DeleteResponse:
    meeting = db.scalar(select(Meeting).where(Meeting.id == meeting_id))
    if meeting is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meeting not found.")

    try:
        # Delete segments first so RESTRICT FK on speaker_id never blocks participant cascade.
        db.execute(delete(TranscriptSegment).where(TranscriptSegment.meeting_id == meeting_id))
        db.flush()
        db.delete(meeting)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return DeleteResponse(deleted=True, id=meeting_id)


def regenerate_meeting_notes(db: Session, meeting_id: int) -> MeetingDetail:
    meeting = _load_meeting_or_404(db, meeting_id)
    if meeting.summary is not None and meeting.summary.source == "curated":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This summary was written by hand.",
        )

    try:
        _persist_extractive_notes(db, meeting, replace_action_items=False)
        meeting.updated_at = _utc_now_naive()
        db.commit()
    except Exception:
        db.rollback()
        raise

    return _to_detail(_load_meeting_or_404(db, meeting_id))


def export_meeting(db: Session, meeting_id: int, export_format: str) -> tuple[str, str, str]:
    fmt = export_format.strip().lower()
    if fmt not in {"md", "txt"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Export format must be 'md' or 'txt'.",
        )

    meeting = _load_meeting_or_404(db, meeting_id)
    slug = re.sub(r"[^a-z0-9]+", "-", meeting.title.lower()).strip("-") or f"meeting-{meeting.id}"

    if fmt == "md":
        return f"{slug}.md", "text/markdown; charset=utf-8", export_meeting_markdown(meeting)
    return f"{slug}.txt", "text/plain; charset=utf-8", export_meeting_text(meeting)
