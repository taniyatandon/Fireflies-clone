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
from app.services.ai_insights_service import AIInsightsService, _action_similarity_tokens
from app.services.exporter import export_meeting_markdown, export_meeting_text
from app.services.notes_builder import build_extractive_notes
from app.services.transcript_parser import (
    NON_PARTICIPANT_LABELS,
    TranscriptValidationError,
    extract_transcript_metadata,
    normalize_participant_name,
    parse_transcript,
)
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


def _host_info(meeting: Meeting) -> tuple[str | None, bool]:
    host = next((p for p in meeting.participants if p.role == "host"), None)
    if host is not None:
        return host.name, host.name.strip().lower() == meeting.owner.name.strip().lower()
    return None, False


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
        created_by=meeting.owner.name,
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
        due_date=item.due_date,
        due_date_text=item.due_date_text,
        due_date_status=item.due_date_status,
        commitment_status=item.commitment_status,
        source_segment_id=item.source_segment_id,
        source_start_ms=item.source_start_ms,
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
        created_by=meeting.owner.name,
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
                end_ms=ch.end_ms,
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
        p_norm = " ".join(participant.strip().lower().split())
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
                created_by=meeting.owner.name,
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


def _persist_extractive_notes(
    db: Session,
    meeting: Meeting,
    *,
    replace_action_items: bool,
    ai_service: AIInsightsService | None = None,
) -> None:
    notes = build_extractive_notes(
        meeting.segments,
        participants=meeting.participants,
        meeting_started_at=meeting.started_at,
    )
    active_ai = ai_service or AIInsightsService()
    summary_result = active_ai.generate_summary_and_key_points(
        meeting.segments,
        participants=meeting.participants,
        meeting_title=meeting.title,
        meeting_started_at=meeting.started_at,
        fallback_notes=notes,
    )
    phase4_result = active_ai.generate_topics_chapters_and_notes(
        meeting.segments,
        participants=meeting.participants,
        meeting_title=meeting.title,
        meeting_started_at=meeting.started_at,
        fallback_notes=notes,
    )

    if meeting.summary is None:
        db.add(
            Summary(
                meeting_id=meeting.id,
                overview=summary_result.overview,
                notes=phase4_result.notes,
                source=summary_result.source,
                template="general",
            )
        )
    else:
        meeting.summary.overview = summary_result.overview
        meeting.summary.notes = phase4_result.notes
        meeting.summary.source = summary_result.source

    db.execute(delete(SummaryPoint).where(SummaryPoint.meeting_id == meeting.id))
    db.execute(delete(Chapter).where(Chapter.meeting_id == meeting.id))
    db.execute(delete(Topic).where(Topic.meeting_id == meeting.id))

    for pos, text_val in enumerate(summary_result.key_points):
        db.add(SummaryPoint(meeting_id=meeting.id, text=text_val, position=pos))

    for ch in phase4_result.chapters:
        db.add(
            Chapter(
                meeting_id=meeting.id,
                title=ch.title,
                start_ms=ch.start_ms,
                end_ms=ch.end_ms,
                body=ch.body,
                position=ch.position,
            )
        )

    for pos, label in enumerate(phase4_result.topics):
        db.add(Topic(meeting_id=meeting.id, label=label, position=pos))

    if replace_action_items:
        action_result = active_ai.generate_action_items(
            meeting.segments,
            participants=meeting.participants,
            meeting_title=meeting.title,
            meeting_started_at=meeting.started_at,
            fallback_notes=notes,
        )
        db.execute(delete(ActionItem).where(ActionItem.meeting_id == meeting.id))
        for item in action_result.items:
            db.add(
                ActionItem(
                    meeting_id=meeting.id,
                    assignee_id=item.assignee_id,
                    assignee_label=item.assignee_label,
                    text=item.text,
                    due_date=item.due_date,
                    due_date_text=item.due_date_text,
                    due_date_status=item.due_date_status,
                    commitment_status=item.commitment_status,
                    source_segment_id=item.source_segment_id,
                    source_start_ms=item.source_start_ms,
                    completed=False,
                    is_user_edited=False,
                    position=item.position,
                )
            )


def _collect_unique_names(raw_names: list[str], *, exclude_non_participants: bool = True) -> list[str]:
    deduped: list[str] = []
    seen: set[str] = set()
    for raw in raw_names:
        cleaned = normalize_participant_name(raw, exclude_non_participants=exclude_non_participants)
        if not cleaned:
            continue
        lower = cleaned.lower()
        if lower not in seen:
            seen.add(lower)
            deduped.append(cleaned)
    return deduped


def _extract_distinct_cue_speakers(parsed_cues) -> list[str]:
    return _collect_unique_names([cue.speaker_label for cue in parsed_cues])


def normalize_existing_participants(db: Session) -> int:
    """Safely normalize casing, deduplicate case-insensitively per meeting, and remove metadata participant rows."""
    meetings = db.scalars(
        select(Meeting).options(
            selectinload(Meeting.participants),
            selectinload(Meeting.segments),
            selectinload(Meeting.action_items),
        )
    ).all()

    changes = 0
    for meeting in meetings:
        if not meeting.participants:
            continue

        by_lower: dict[str, Participant] = {}
        ordered = sorted(meeting.participants, key=lambda p: (0 if p.role == "host" else 1, p.id))
        for participant in ordered:
            norm = normalize_participant_name(participant.name)
            if norm is None:
                for seg in meeting.segments:
                    if seg.speaker_id == participant.id:
                        seg.speaker_id = None
                for item in meeting.action_items:
                    if item.assignee_id == participant.id:
                        item.assignee_label = item.assignee_label or participant.name
                        item.assignee_id = None
                db.flush()
                db.delete(participant)
                changes += 1
                continue

            key = norm.lower()
            existing_canonical = by_lower.get(key)
            if existing_canonical is None:
                by_lower[key] = participant
                if participant.name != norm:
                    participant.name = norm
                    participant.avatar_color = avatar_color_for_name(norm)
                    for seg in meeting.segments:
                        if seg.speaker_id == participant.id:
                            seg.speaker_label = norm
                    for item in meeting.action_items:
                        if item.assignee_id == participant.id:
                            item.assignee_label = norm
                    changes += 1
            else:
                if participant.role == "host":
                    existing_canonical.role = "host"
                for seg in meeting.segments:
                    if seg.speaker_id == participant.id:
                        seg.speaker_id = existing_canonical.id
                        seg.speaker_label = existing_canonical.name
                for item in meeting.action_items:
                    if item.assignee_id == participant.id:
                        item.assignee_id = existing_canonical.id
                        item.assignee_label = existing_canonical.name
                db.flush()
                db.delete(participant)
                changes += 1

    if changes > 0:
        db.commit()
    return changes


def sync_missing_transcript_participants(db: Session) -> int:
    """Normalize existing participant records and backfill missing distinct transcript speakers without alias merging."""
    normalize_existing_participants(db)

    meetings = db.scalars(
        select(Meeting).options(
            selectinload(Meeting.participants),
            selectinload(Meeting.segments),
        )
    ).all()

    added_count = 0
    for meeting in meetings:
        if not meeting.segments:
            continue

        seen_lower = {p.name.strip().lower() for p in meeting.participants}
        distinct_speakers = _collect_unique_names([seg.speaker_label for seg in meeting.segments])

        for speaker_name in distinct_speakers:
            key = speaker_name.lower()
            if key in seen_lower:
                continue
            seen_lower.add(key)
            db.add(
                Participant(
                    meeting_id=meeting.id,
                    name=speaker_name,
                    role="guest",
                    avatar_color=avatar_color_for_name(speaker_name),
                )
            )
            added_count += 1

    if added_count > 0:
        db.commit()
    return added_count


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
    host_name: str | None = None,
    raw_byte_size: int | None = None,
) -> MeetingDetail:
    cleaned_title = title.strip()
    if not cleaned_title:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Title is required.")

    meta = extract_transcript_metadata(transcript_text, transcript_format)
    try:
        parsed_cues = parse_transcript(
            transcript_text,
            transcript_format,
            raw_byte_size=raw_byte_size,
            meeting_title=cleaned_title,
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

        # Combine explicitly submitted participants and transcript metadata Participants: header, excluding labels
        declared_names = _collect_unique_names([*participant_names, *meta.participants])
        declared_lower_set = {name.lower() for name in declared_names}

        # Resolve explicit actual host ONLY from explicit metadata/form input (never infer from creator/speaker)
        raw_host_candidate = host_name.strip() if host_name and host_name.strip() else meta.host_name
        resolved_host = normalize_participant_name(raw_host_candidate) if raw_host_candidate else None

        distinct_speakers = _extract_distinct_cue_speakers(parsed_cues)
        resolved_names = _collect_unique_names(
            distinct_speakers + declared_names + ([resolved_host] if resolved_host else [])
        )
        host_lower = resolved_host.lower() if resolved_host else None

        declared_participants_by_lower: dict[str, Participant] = {}
        for name in resolved_names:
            participant = Participant(
                meeting_id=meeting.id,
                name=name,
                role="host" if host_lower and name.lower() == host_lower else "guest",
                avatar_color=avatar_color_for_name(name),
            )
            db.add(participant)
            db.flush()
            if name.lower() in declared_lower_set:
                declared_participants_by_lower[name.lower()] = participant

        created_segments: list[TranscriptSegment] = []
        for cue in parsed_cues:
            cue_norm = normalize_participant_name(cue.speaker_label)
            matched = declared_participants_by_lower.get(cue_norm.lower()) if cue_norm else None
            display_label = cue_norm if cue_norm is not None else (
                " ".join(cue.speaker_label.strip().split()) or "Speaker"
            )
            seg = TranscriptSegment(
                meeting_id=meeting.id,
                speaker_id=matched.id if matched is not None else None,
                speaker_label=matched.name if matched is not None else display_label,
                start_ms=cue.start_ms,
                end_ms=cue.end_ms,
                text=cue.text,
                position=cue.position,
            )
            db.add(seg)
            created_segments.append(seg)

        db.flush()
        db.refresh(meeting, attribute_names=["segments", "participants"])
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
        host_name=payload.host_name,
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
            deduped_entries: dict[str, tuple[int | None, str, str | None, str]] = {}

            for entry in payload.participants:
                collapsed = " ".join(entry.name.strip().split())
                if not collapsed:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Participant name cannot be empty.",
                    )
                normalized_name = normalize_participant_name(collapsed)
                if normalized_name is None:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f'"{collapsed}" is a metadata label and cannot be a participant.',
                    )

                key = normalized_name.lower()
                email_val = entry.email.strip() if entry.email else None
                if key not in deduped_entries:
                    deduped_entries[key] = (entry.id, normalized_name, email_val, entry.role)
                else:
                    prev_id, prev_name, prev_email, prev_role = deduped_entries[key]
                    merged_id = prev_id if prev_id is not None else entry.id
                    merged_email = prev_email or email_val
                    merged_role = "host" if (prev_role == "host" or entry.role == "host") else "guest"
                    deduped_entries[key] = (merged_id, prev_name, merged_email, merged_role)

            kept_ids: set[int] = set()
            canonical_by_lower: dict[str, Participant] = {}

            for key, (entry_id, cleaned_name, email_val, role_val) in deduped_entries.items():
                if entry_id is not None:
                    existing = existing_by_id.get(entry_id)
                    if existing is None:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Participant {entry_id} does not belong to this meeting.",
                        )
                    kept_ids.add(existing.id)
                    name_changed = existing.name != cleaned_name
                    existing.name = cleaned_name
                    existing.email = email_val
                    existing.role = role_val
                    existing.avatar_color = avatar_color_for_name(cleaned_name)
                    canonical_by_lower[key] = existing

                    if name_changed:
                        for seg in meeting.segments:
                            if seg.speaker_id == existing.id:
                                seg.speaker_label = cleaned_name
                        for item in meeting.action_items:
                            if item.assignee_id == existing.id:
                                item.assignee_label = cleaned_name
                else:
                    created_p = Participant(
                        meeting_id=meeting.id,
                        name=cleaned_name,
                        email=email_val,
                        role=role_val,
                        avatar_color=avatar_color_for_name(cleaned_name),
                    )
                    db.add(created_p)
                    db.flush()
                    canonical_by_lower[key] = created_p

            for participant_id, existing in existing_by_id.items():
                if participant_id in kept_ids:
                    continue

                norm_existing = normalize_participant_name(existing.name)
                merge_target = canonical_by_lower.get(norm_existing.lower()) if norm_existing else None
                if merge_target is not None:
                    for seg in meeting.segments:
                        if seg.speaker_id == participant_id:
                            seg.speaker_id = merge_target.id
                            seg.speaker_label = merge_target.name
                    for item in meeting.action_items:
                        if item.assignee_id == participant_id:
                            item.assignee_id = merge_target.id
                            item.assignee_label = merge_target.name
                    db.flush()
                    db.delete(existing)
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

        if "host_name" in payload.model_fields_set:
            db.flush()
            db.refresh(meeting, attribute_names=["participants"])
            raw_host = payload.host_name.strip() if payload.host_name else ""
            cleaned_host = " ".join(raw_host.split())
            if not cleaned_host or cleaned_host.lower() in {"unknown", "none", "n/a", "na", "tbd"}:
                for p in meeting.participants:
                    p.role = "guest"
            else:
                normalized_host = normalize_participant_name(cleaned_host)
                if normalized_host is None:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Host name cannot be a metadata label.",
                    )
                matched_participant = next(
                    (p for p in meeting.participants if p.name.strip().lower() == normalized_host.lower()),
                    None,
                )
                for p in meeting.participants:
                    p.role = "host" if matched_participant is not None and p.id == matched_participant.id else "guest"
                if matched_participant is None:
                    db.add(
                        Participant(
                            meeting_id=meeting.id,
                            name=normalized_host,
                            role="host",
                            avatar_color=avatar_color_for_name(normalized_host),
                        )
                    )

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


def _sync_regenerated_action_items(db: Session, meeting: Meeting, extracted_items) -> None:
    """Replace only unedited open action items while preserving user-edited and completed tasks."""
    preserved = sorted(
        (item for item in meeting.action_items if item.is_user_edited or item.completed),
        key=lambda i: (i.position, i.id),
    )
    replaceable_ids = [
        item.id for item in meeting.action_items if not item.is_user_edited and not item.completed
    ]
    if replaceable_ids:
        db.execute(delete(ActionItem).where(ActionItem.id.in_(replaceable_ids)))

    preserved_texts: set[str] = set()
    preserved_seg_ids: set[int] = set()
    preserved_sigs: list[tuple[str | None, set[str]]] = []
    for pos, existing in enumerate(preserved):
        existing.position = pos
        norm_txt = " ".join(existing.text.strip().lower().split())
        preserved_texts.add(norm_txt)
        if existing.source_segment_id is not None:
            preserved_seg_ids.add(existing.source_segment_id)
        owner = (
            existing.assignee.name.strip().lower()
            if existing.assignee is not None
            else (existing.assignee_label.strip().lower() if existing.assignee_label else None)
        )
        preserved_sigs.append((owner, _action_similarity_tokens(existing.text)))

    next_pos = len(preserved)
    for item in extracted_items:
        norm_txt = " ".join(item.text.strip().lower().split())
        if norm_txt in preserved_texts:
            continue
        if item.source_segment_id is not None and item.source_segment_id in preserved_seg_ids:
            continue

        item_owner = item.assignee_label.strip().lower() if item.assignee_label else None
        item_tokens = _action_similarity_tokens(item.text)
        is_dup = False
        if item_tokens:
            for prev_owner, prev_tokens in preserved_sigs:
                if prev_owner != item_owner or not prev_tokens:
                    continue
                union = len(item_tokens | prev_tokens)
                overlap = len(item_tokens & prev_tokens)
                if union > 0 and overlap / union >= 0.65:
                    is_dup = True
                    break
        if is_dup:
            continue

        db.add(
            ActionItem(
                meeting_id=meeting.id,
                assignee_id=item.assignee_id,
                assignee_label=item.assignee_label,
                text=item.text,
                due_date=item.due_date,
                due_date_text=item.due_date_text,
                due_date_status=item.due_date_status,
                commitment_status=item.commitment_status,
                source_segment_id=item.source_segment_id,
                source_start_ms=item.source_start_ms,
                completed=False,
                is_user_edited=False,
                position=next_pos,
            )
        )
        next_pos += 1


def regenerate_meeting_notes(
    db: Session,
    meeting_id: int,
    *,
    ai_service: AIInsightsService | None = None,
) -> MeetingDetail:
    meeting = _load_meeting_or_404(db, meeting_id)
    if meeting.summary is not None and meeting.summary.source == "curated":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This summary was written by hand.",
        )

    try:
        # Run all AI generation and validation before mutating DB rows so failures cannot leave partial writes.
        fallback_notes = build_extractive_notes(
            meeting.segments,
            participants=meeting.participants,
            meeting_started_at=meeting.started_at,
        )
        active_ai = ai_service or AIInsightsService()
        summary_result = active_ai.generate_summary_and_key_points(
            meeting.segments,
            participants=meeting.participants,
            meeting_title=meeting.title,
            meeting_started_at=meeting.started_at,
            fallback_notes=fallback_notes,
        )
        phase4_result = active_ai.generate_topics_chapters_and_notes(
            meeting.segments,
            participants=meeting.participants,
            meeting_title=meeting.title,
            meeting_started_at=meeting.started_at,
            fallback_notes=fallback_notes,
        )
        action_result = active_ai.generate_action_items(
            meeting.segments,
            participants=meeting.participants,
            meeting_title=meeting.title,
            meeting_started_at=meeting.started_at,
            fallback_notes=fallback_notes,
        )

        was_already_llm = meeting.summary is not None and meeting.summary.source == "llm"
        has_existing_phase4 = bool(meeting.topics) or bool(meeting.chapters) or (
            meeting.summary is not None and bool(meeting.summary.notes.strip())
        )
        has_existing_action_items = len(meeting.action_items) > 0

        update_phase2 = summary_result.source == "llm" or not was_already_llm
        update_phase4 = phase4_result.source == "llm" or (not was_already_llm and not has_existing_phase4)
        # Preserve persisted action items when Phase 3 LLM fails even on mixed-provenance meetings
        # (e.g., initial Phase 2 fell back to 'extractive' while Phase 3 saved LLM action items).
        update_phase3 = action_result.source == "llm" or not has_existing_action_items

        if meeting.summary is None:
            db.add(
                Summary(
                    meeting_id=meeting.id,
                    overview=summary_result.overview,
                    notes=phase4_result.notes,
                    source=summary_result.source,
                    template="general",
                )
            )
        else:
            if update_phase2:
                meeting.summary.overview = summary_result.overview
                meeting.summary.source = summary_result.source
            if update_phase4:
                meeting.summary.notes = phase4_result.notes

        if update_phase2:
            db.execute(delete(SummaryPoint).where(SummaryPoint.meeting_id == meeting.id))
            for pos, text_val in enumerate(summary_result.key_points):
                db.add(SummaryPoint(meeting_id=meeting.id, text=text_val, position=pos))

        if update_phase4:
            db.execute(delete(Chapter).where(Chapter.meeting_id == meeting.id))
            for ch in phase4_result.chapters:
                db.add(
                    Chapter(
                        meeting_id=meeting.id,
                        title=ch.title,
                        start_ms=ch.start_ms,
                        end_ms=ch.end_ms,
                        body=ch.body,
                        position=ch.position,
                    )
                )

            db.execute(delete(Topic).where(Topic.meeting_id == meeting.id))
            for pos, label in enumerate(phase4_result.topics):
                db.add(Topic(meeting_id=meeting.id, label=label, position=pos))

        if update_phase3:
            _sync_regenerated_action_items(db, meeting, action_result.items)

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
