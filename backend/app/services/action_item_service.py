from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.meeting import ActionItem, Meeting, Participant
from app.schemas.action_item import ActionItemCreateIn, ActionItemPatchIn
from app.schemas.meeting import ActionItemOut, DeleteResponse


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _to_out(item: ActionItem) -> ActionItemOut:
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


def _resolve_assignee(
    db: Session,
    meeting_id: int,
    assignee_id: int | None,
    assignee_label: str | None,
) -> tuple[int | None, str | None]:
    if assignee_id is not None:
        participant = db.scalar(
            select(Participant).where(
                Participant.id == assignee_id,
                Participant.meeting_id == meeting_id,
            )
        )
        if participant is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Assignee participant does not belong to this meeting.",
            )
        return participant.id, participant.name

    if assignee_label is not None:
        cleaned = " ".join(assignee_label.strip().split())
        if not cleaned:
            return None, None
        matched = db.scalar(
            select(Participant).where(
                Participant.meeting_id == meeting_id,
                func.lower(func.trim(Participant.name)) == cleaned.lower(),
            )
        )
        if matched is not None:
            return matched.id, matched.name
        return None, cleaned

    return None, None


def create_action_item(db: Session, meeting_id: int, payload: ActionItemCreateIn) -> ActionItemOut:
    meeting = db.scalar(select(Meeting).where(Meeting.id == meeting_id))
    if meeting is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meeting not found.")

    cleaned_text = payload.text.strip()
    if not cleaned_text:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Action item text is required.")

    assignee_id, assignee_label = _resolve_assignee(
        db, meeting_id, payload.assignee_id, payload.assignee_label
    )

    max_pos = db.scalar(
        select(func.max(ActionItem.position)).where(ActionItem.meeting_id == meeting_id)
    )
    next_pos = 0 if max_pos is None else max_pos + 1

    try:
        item = ActionItem(
            meeting_id=meeting_id,
            assignee_id=assignee_id,
            assignee_label=assignee_label,
            text=cleaned_text,
            due_date=payload.due_date.strip() if payload.due_date and payload.due_date.strip() else None,
            due_date_text=payload.due_date_text.strip() if payload.due_date_text and payload.due_date_text.strip() else None,
            due_date_status=payload.due_date_status,
            commitment_status="confirmed",
            completed=False,
            completed_at=None,
            is_user_edited=True,
            position=next_pos,
        )
        db.add(item)
        db.commit()
    except Exception:
        db.rollback()
        raise

    loaded = db.scalar(
        select(ActionItem)
        .where(ActionItem.id == item.id)
        .options(selectinload(ActionItem.assignee))
    )
    return _to_out(loaded)


def patch_action_item(db: Session, item_id: int, payload: ActionItemPatchIn) -> ActionItemOut:
    item = db.scalar(
        select(ActionItem)
        .where(ActionItem.id == item_id)
        .options(selectinload(ActionItem.assignee))
    )
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Action item not found.")

    fields = payload.model_fields_set

    try:
        if "text" in fields:
            if payload.text is None or not payload.text.strip():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Action item text cannot be empty.",
                )
            item.text = payload.text.strip()

        if "assignee_id" in fields or "assignee_label" in fields:
            next_id = payload.assignee_id if "assignee_id" in fields else None
            next_label = payload.assignee_label if "assignee_label" in fields else None
            resolved_id, resolved_label = _resolve_assignee(
                db, item.meeting_id, next_id, next_label
            )
            item.assignee_id = resolved_id
            item.assignee_label = resolved_label

        if "due_date" in fields:
            item.due_date = payload.due_date.strip() if payload.due_date and payload.due_date.strip() else None

        if "due_date_text" in fields:
            item.due_date_text = (
                payload.due_date_text.strip()
                if payload.due_date_text and payload.due_date_text.strip()
                else None
            )

        if "due_date_status" in fields:
            item.due_date_status = payload.due_date_status

        if "completed" in fields and payload.completed is not None:
            item.completed = payload.completed
            item.completed_at = _utc_now_naive() if payload.completed else None

        if "position" in fields and payload.position is not None:
            item.position = payload.position

        if fields:
            item.is_user_edited = True

        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    db.refresh(item)
    loaded = db.scalar(
        select(ActionItem)
        .where(ActionItem.id == item.id)
        .options(selectinload(ActionItem.assignee))
    )
    return _to_out(loaded)


def delete_action_item(db: Session, item_id: int) -> DeleteResponse:
    item = db.scalar(select(ActionItem).where(ActionItem.id == item_id))
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Action item not found.")

    try:
        db.delete(item)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return DeleteResponse(deleted=True, id=item_id)
