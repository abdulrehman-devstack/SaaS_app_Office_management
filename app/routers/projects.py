from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.dependencies.auth_deps import get_current_user
from app.db.session import get_db
from app.models import (
    Client,
    PriorityLevel,
    Project,
    ProjectMember,
    ProjectStatus,
    User,
    UserRole,
)
from app.schemas.project import (
    ProjectCreate,
    ProjectListResponse,
    ProjectMemberAssign,
    ProjectMemberResponse,
    ProjectResponse,
    ProjectUpdate,
)

router = APIRouter(prefix="/api/v1/projects", tags=["Projects"])


def _role_value(user: User) -> str:
    return user.role_name.value if hasattr(user.role_name, "value") else str(user.role_name)


def _ensure_staff_can_manage(user: User) -> None:
    if _role_value(user) not in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Admin or Manager can manage projects.",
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

# project addition 

@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_staff_can_manage(current_user)

    client = db.query(Client).filter(Client.id == payload.client_id).first()
    if not client:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")

    if payload.start_date and payload.due_date and payload.due_date < payload.start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="due_date cannot be earlier than start_date.",
        )
        
        # view 

    project = Project(
        client_id=payload.client_id,
        name=payload.name.strip(),
        description=payload.description,
        status=payload.status,
        priority=payload.priority,
        start_date=payload.start_date,
        due_date=payload.due_date,
    )
    db.add(project)
    db.flush()

    unique_member_ids = set(payload.member_ids)
    for uid in unique_member_ids:
        member_user = db.query(User).filter(User.id == uid).first()
        if not member_user:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"User with id {uid} not found",
            )
        db.add(ProjectMember(project_id=project.id, user_id=uid))

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate project member assignment.",
        )

    db.refresh(project)
    return project

# todays work done 

@router.get("", response_model=ProjectListResponse)
def list_projects(
    q: str | None = Query(default=None, description="Search by project name or description"),
    status_filter: ProjectStatus | None = Query(default=None, alias="status"),
    priority_filter: PriorityLevel | None = Query(default=None, alias="priority"),
    client_id: int | None = Query(default=None, gt=0),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    role_val = _role_value(current_user)
    query = db.query(Project)

    if role_val == UserRole.CLIENT.value:
        if not current_user.client_id:#type:ignore
            return ProjectListResponse(items=[], total=0, skip=skip, limit=limit) 
        query = query.filter(Project.client_id == current_user.client_id)
    elif role_val == UserRole.TEAM_MEMBER.value:
        query = query.join(ProjectMember, ProjectMember.project_id == Project.id).filter(
            ProjectMember.user_id == current_user.id
        )
    elif role_val not in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    if client_id is not None:
        query = query.filter(Project.client_id == client_id)
    if status_filter is not None:
        query = query.filter(Project.status == status_filter)
    if priority_filter is not None:
        query = query.filter(Project.priority == priority_filter)

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Project.name.ilike(pattern),
                Project.description.ilike(pattern),
            )
        )

    total = query.count()
    items = query.order_by(Project.created_at.desc()).offset(skip).limit(limit).all()
    return ProjectListResponse(items=items, total=total, skip=skip, limit=limit) #type:ignore


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if not _can_view_project(db, current_user, project):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return project


@router.patch("/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: int,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_staff_can_manage(current_user)
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    data = payload.model_dump(exclude_unset=True)
    new_start = data.get("start_date", project.start_date)
    new_due = data.get("due_date", project.due_date)
    if new_start and new_due and new_due < new_start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="due_date cannot be earlier than start_date.",
        )

    if "name" in data and data["name"] is not None:
        project.name = data["name"].strip()
    if "description" in data:
        project.description = data["description"]
    if "status" in data and data["status"] is not None:
        project.status = data["status"]
    if "priority" in data and data["priority"] is not None:
        project.priority = data["priority"]
    if "start_date" in data:
        project.start_date = data["start_date"]
    if "due_date" in data:
        project.due_date = data["due_date"]

    db.commit()
    db.refresh(project)
    return project


@router.post(
    "/{project_id}/members",
    response_model=ProjectMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def assign_project_member(
    project_id: int,
    payload: ProjectMemberAssign,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_staff_can_manage(current_user)

    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    user = db.query(User).filter(User.id == payload.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    existing = (
        db.query(ProjectMember)
        .filter(ProjectMember.project_id == project_id, ProjectMember.user_id == payload.user_id)
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already assigned to this project.",
        )

    member = ProjectMember(project_id=project_id, user_id=payload.user_id)
    db.add(member)
    db.commit()
    db.refresh(member)
    return member

# project id to member 

@router.get("/{project_id}/members", response_model=list[ProjectMemberResponse])
def list_project_members(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if not _can_view_project(db, current_user, project):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    return (
        db.query(ProjectMember)
        .filter(ProjectMember.project_id == project_id)
        .order_by(ProjectMember.assigned_at.asc())
        .all()
    )


@router.delete("/{project_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_project_member(
    project_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_staff_can_manage(current_user)

    member = (
        db.query(ProjectMember)
        .filter(ProjectMember.project_id == project_id, ProjectMember.user_id == user_id)
        .first()
    )
    if not member:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project member not found")

    db.delete(member)
    db.commit()
    return None