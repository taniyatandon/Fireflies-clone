from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.action_item import ActionItemCreateIn, ActionItemPatchIn
from app.schemas.meeting import ActionItemOut, DeleteResponse
from app.services.action_item_service import (
    create_action_item,
    delete_action_item,
    patch_action_item,
)

router = APIRouter(prefix="/api", tags=["action-items"])


@router.post(
    "/meetings/{meeting_id}/action-items",
    response_model=ActionItemOut,
    status_code=status.HTTP_201_CREATED,
)
def create_action_item_endpoint(
    meeting_id: int,
    payload: ActionItemCreateIn,
    db: Session = Depends(get_db),
) -> ActionItemOut:
    return create_action_item(db, meeting_id, payload)


@router.patch("/action-items/{item_id}", response_model=ActionItemOut)
def patch_action_item_endpoint(
    item_id: int,
    payload: ActionItemPatchIn,
    db: Session = Depends(get_db),
) -> ActionItemOut:
    return patch_action_item(db, item_id, payload)


@router.delete("/action-items/{item_id}", response_model=DeleteResponse)
def delete_action_item_endpoint(
    item_id: int,
    db: Session = Depends(get_db),
) -> DeleteResponse:
    return delete_action_item(db, item_id)
