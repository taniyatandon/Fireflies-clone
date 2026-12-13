from typing import Literal

from pydantic import BaseModel, Field


class ActionItemCreateIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)
    assignee_id: int | None = None
    assignee_label: str | None = Field(default=None, max_length=120)
    due_date: str | None = Field(default=None, max_length=32)
    due_date_text: str | None = Field(default=None, max_length=120)
    due_date_status: Literal["confirmed", "tentative", "unresolved"] | None = None


class ActionItemPatchIn(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=1000)
    assignee_id: int | None = None
    assignee_label: str | None = Field(default=None, max_length=120)
    due_date: str | None = Field(default=None, max_length=32)
    due_date_text: str | None = Field(default=None, max_length=120)
    due_date_status: Literal["confirmed", "tentative", "unresolved"] | None = None
    completed: bool | None = None
    position: int | None = Field(default=None, ge=0)
