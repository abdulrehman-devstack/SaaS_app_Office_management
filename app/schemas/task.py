from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field
from app.models import PriorityLevel, TaskStatus

class TaskCreate(BaseModel):
    project_id: int = Field(..., gt=0)
    assignee_id: int | None = Field(default=None, gt=0)
    title: str = Field(..., min_length=2, max_length=180)
    description: str | None = None
    status: TaskStatus = TaskStatus.TODO
    priority: PriorityLevel = PriorityLevel.MEDIUM
    due_date: date | None = None


class TaskUpdate(BaseModel):
    assignee_id: int | None = Field(default=None, gt=0)
    title: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = None
    status: TaskStatus | None = None
    priority: PriorityLevel | None = None
    due_date: date | None = None


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    assignee_id: int | None
    title: str
    description: str | None
    status: TaskStatus
    priority: PriorityLevel
    due_date: date | None
    created_at: datetime
    updated_at: datetime


class TaskListResponse(BaseModel):
    items: list[TaskResponse]
    total: int
    skip: int
    limit: int