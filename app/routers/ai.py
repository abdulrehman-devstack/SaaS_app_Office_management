from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.dependencies.auth_deps import get_current_user
from app.models import Client, Project, ProjectMember, Task, User, UserRole
from app.schemas.ai import (
    AssistantRequest,
    AssistantResponse,
    ClientUpdateDraftRequest,
    ClientUpdateDraftResponse,
    ProjectSummaryResponse,
    TaskPlanResponse,
)
from app.services.ai_service import AIServiceError, generate_structured_ai_response

router = APIRouter(prefix="/api/v1/ai", tags=["AI Features"])

# ai ko batana ke kia karna hai 

def _role_value(user: User) -> str:
    return user.role_name.value if hasattr(user.role_name, "value") else str(user.role_name)


def _ensure_staff(user: User) -> None:
    if _role_value(user) not in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Admin or Manager can use this AI feature.",
        )


def _can_view_project(db: Session, user: User, project: Project) -> bool:
    role_val = _role_value(user)
    if role_val in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        return True
    if role_val == UserRole.CLIENT.value:
        return user.client_id is not None and project.client_id == user.client_id #type:ignore
    if role_val == UserRole.TEAM_MEMBER.value:
        return (
            db.query(ProjectMember)
            .filter(ProjectMember.project_id == project.id, ProjectMember.user_id == user.id)
            .first()
            is not None
        )
    return False


def _build_scoped_workspace_context(db: Session, user: User) -> dict:
    role_val = _role_value(user)

    if role_val in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        clients = db.query(Client).limit(50).all()
        projects = db.query(Project).limit(50).all()
        tasks = db.query(Task).limit(100).all()
    elif role_val == UserRole.CLIENT.value:
        if not user.client_id: #type:ignore
            return {"role": role_val, "clients": [], "projects": [], "tasks": []}
        clients = db.query(Client).filter(Client.id == user.client_id).all()
        projects = db.query(Project).filter(Project.client_id == user.client_id).all()
        project_ids = [p.id for p in projects]
        tasks = db.query(Task).filter(Task.project_id.in_(project_ids)).all() if project_ids else []
    elif role_val == UserRole.TEAM_MEMBER.value:
        member_project_ids = [
            row[0]
            for row in db.query(ProjectMember.project_id)
            .filter(ProjectMember.user_id == user.id)
            .all()
        ]
        projects = db.query(Project).filter(Project.id.in_(member_project_ids)).all() if member_project_ids else []
        client_ids = {p.client_id for p in projects if p.client_id is not None}
        clients = db.query(Client).filter(Client.id.in_(client_ids)).all() if client_ids else []
        tasks = db.query(Task).filter(Task.project_id.in_(member_project_ids)).all() if member_project_ids else []
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

# api ko data do taky ai link se user data ke mutabiq kam kary 

    return {
        "role": role_val,
        "clients": [{"id": c.id, "name": c.name, "status": c.status} for c in clients],
        "projects": [
            {
                "id": p.id,
                "client_id": p.client_id,
                "name": p.name,
                "status": p.status.value if hasattr(p.status, "value") else str(p.status),
                "priority": p.priority.value if hasattr(p.priority, "value") else str(p.priority),
                "due_date": str(p.due_date) if p.due_date else None, #type:ignore
            }
            for p in projects
        ],
        "tasks": [
            {
                "id": t.id,
                "project_id": t.project_id,
                "title": t.title,
                "status": t.status.value if hasattr(t.status, "value") else str(t.status),
                "priority": t.priority.value if hasattr(t.priority, "value") else str(t.priority),
                "due_date": str(t.due_date) if t.due_date else None, #type:ignore
            }
            for t in tasks
        ],
    }


@router.post("/assistant", response_model=AssistantResponse)
def workspace_ai_assistant(
    payload: AssistantRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    scoped_context = _build_scoped_workspace_context(db, current_user)
    try:
        result = generate_structured_ai_response(
            system_prompt=(
                "You are a read-only workspace assistant. Answer ONLY from the provided "
                "Authorized Workspace Context. Do not invent facts or reference outside data."
            ),
            user_prompt=payload.question,
            scoped_context=scoped_context,
            output_schema=AssistantResponse,
        )
        return result
    except AIServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


@router.post("/generate-tasks", response_model=TaskPlanResponse)
def generate_task_plan(
    requirement_text: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_staff(current_user)
    if not requirement_text.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Requirement cannot be empty.")

    try:
        result = generate_structured_ai_response(
            system_prompt=(
                "Break down the user requirement into actionable tasks and subtasks. "
                "Return a draft plan only; do not assume anything was saved to the database."
            ),
            user_prompt=requirement_text.strip(),
            scoped_context={"role": _role_value(current_user)},
            output_schema=TaskPlanResponse,
        )
        return result
    except AIServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


@router.get("/project-summary/{project_id}", response_model=ProjectSummaryResponse)
def project_summary_and_risks(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if not _can_view_project(db, current_user, project):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    tasks = db.query(Task).filter(Task.project_id == project.id).all()
    context = {
        "project": {
            "id": project.id,
            "name": project.name,
            "description": project.description,
            "status": project.status.value if hasattr(project.status, "value") else str(project.status),
            "priority": project.priority.value if hasattr(project.priority, "value") else str(project.priority),
            "start_date": str(project.start_date) if project.start_date else None, #type:ignore
            "due_date": str(project.due_date) if project.due_date else None, #type:ignore
        },
        "tasks": [
            {
                "id": t.id,
                "title": t.title,
                "status": t.status.value if hasattr(t.status, "value") else str(t.status),
                "priority": t.priority.value if hasattr(t.priority, "value") else str(t.priority),
                "due_date": str(t.due_date) if t.due_date else None, #type:ignore
            }
            for t in tasks
        ],
    }

    try:
        ai_out = generate_structured_ai_response(
            system_prompt=(
                "Analyze the project and its tasks. Separate verified 'facts' clearly from "
                "'risks' and actionable 'suggestions'."
            ),
            user_prompt="Generate project summary facts, risks, and suggestions.",
            scoped_context=context,
            output_schema=ProjectSummaryResponse,
        )
        return ProjectSummaryResponse(
            project_id=project.id,#type:ignore
            facts=ai_out.facts,#type:ignore
            risks=ai_out.risks,#type:ignore
            suggestions=ai_out.suggestions,#type:ignore
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


@router.post("/client-update-draft/{project_id}", response_model=ClientUpdateDraftResponse)
def draft_client_update_email(
    project_id: int,
    payload: ClientUpdateDraftRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_staff(current_user)
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    client = db.query(Client).filter(Client.id == project.client_id).first() if project.client_id else None #type:ignore
    tasks = db.query(Task).filter(Task.project_id == project.id).all()

    context = {
        "client_name": client.name if client else None,
        "contact_person": client.contact_person if client else None,
        "project": {
            "id": project.id,
            "name": project.name,
            "status": project.status.value if hasattr(project.status, "value") else str(project.status),
            "due_date": str(project.due_date) if project.due_date else None, #type:ignore
        },
        "tasks": [
            {
                "title": t.title,
                "status": t.status.value if hasattr(t.status, "value") else str(t.status),
                "due_date": str(t.due_date) if t.due_date else None, #type:ignore
            }
            for t in tasks
        ],
        "tone": payload.tone,
        "include_next_steps": payload.include_next_steps,
    }

    try:
        ai_out = generate_structured_ai_response(
            system_prompt=(
                "Draft a client update email strictly grounded in the provided project facts. "
                "Do not claim work is completed unless status shows done."
            ),
            user_prompt="Write a clear client update email draft for review before sending.",
            scoped_context=context,
            output_schema=ClientUpdateDraftResponse,
        )
        return ClientUpdateDraftResponse(
            project_id=project.id,#type:ignore
            subject=ai_out.subject,#type:ignore
            body=ai_out.body,#type:ignore
            facts_used=ai_out.facts_used,#type:ignore
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))