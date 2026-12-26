from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field

class CommentCreate(BaseModel):
    project_id: int | None = Field(default=None, gt=0)
    task_id: int | None = Field(default=None, gt=0)
    body: str = Field(..., min_length=1, max_length=3000)
    visibility: Literal["internal", "client"] = "internal"

class CommentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    author_id: int
    project_id: int | None
    task_id: int | None
    body: str
    visibility: str
    created_at: datetime

class ActivityLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    actor_id: int | None
    event_type: str
    entity_type: str
    entity_id: int
    details: dict[str, Any] | None
    created_at: datetime

class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    title: str
    body: str
    is_read: bool
    read_at: datetime | None
    created_at: datetime