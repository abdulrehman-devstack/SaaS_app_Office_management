from typing import Literal
from pydantic import BaseModel, Field


class AssistantRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1500)


class AssistantResponse(BaseModel):
    answer: str
    referenced_areas: list[str] = Field(default_factory=list)


class GeneratedSubtask(BaseModel):
    title: str
    estimated_hours: float | None = Field(default=None, ge=0)


class GeneratedTaskItem(BaseModel):
    title: str
    description: str
    priority: Literal["low", "medium", "high", "urgent"] = "medium"
    subtasks: list[GeneratedSubtask] = Field(default_factory=list)


class TaskPlanResponse(BaseModel):
    objective: str
    tasks: list[GeneratedTaskItem] = Field(default_factory=list)


class ProjectSummaryResponse(BaseModel):
    project_id: int
    facts: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


class ClientUpdateDraftRequest(BaseModel):
    tone: Literal["formal", "friendly", "concise"] = "friendly"
    include_next_steps: bool = True


class ClientUpdateDraftResponse(BaseModel):
    project_id: int
    subject: str
    body: str
    facts_used: list[str] = Field(default_factory=list)