from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field
from app.models import PriorityLevel, ProjectStatus

class ProjectCreate(BaseModel):
    client_id: int = Field(..., gt=0)
    name: str = Field(..., min_length=2, max_length=150)
    description: str | None = None
    status: ProjectStatus = ProjectStatus.PLANNED
    priority: PriorityLevel = PriorityLevel.MEDIUM
    start_date: date | None = None
    due_date: date | None = None
    member_ids: list[int] = Field(default_factory=list)

class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    description: str | None = None
    status: ProjectStatus | None = None
    priority: PriorityLevel | None = None
    start_date: date | None = None
    due_date: date | None = None

class ProjectMemberAssign(BaseModel):
    user_id: int = Field(..., gt=0)

class ProjectMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    user_id: int
    assigned_at: datetime


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    client_id: int
    name: str
    description: str | None
    status: ProjectStatus
    priority: PriorityLevel
    start_date: date | None
    due_date: date | None
    created_at: datetime


class ProjectListResponse(BaseModel):
    items: list[ProjectResponse]
    total: int
    skip: int
    limit: int