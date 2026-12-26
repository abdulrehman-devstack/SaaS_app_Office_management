from datetime import date, timedelta
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.dependencies.auth_deps import get_current_user
from app.models import (
    ActivityLog,
    Notification,
    PriorityLevel,
    Project,
    ProjectMember,
    Task,
    TaskStatus,
    User,
    UserRole,
)
from app.schemas.task import TaskCreate, TaskListResponse, TaskResponse, TaskUpdate
from app.services.email_service import send_email_notification

router = APIRouter(prefix="/api/v1/tasks", tags=["Tasks"])


def _role_value(user: User) -> str:
    return user.role_name.value if hasattr(user.role_name, "value") else str(user.role_name)


def _is_member_of_project(db: Session, user_id: int, project_id: int) -> bool:
    return (
        db.query(ProjectMember)
        .filter(ProjectMember.project_id == project_id, ProjectMember.user_id == user_id)
        .first()
        is not None
    )


def _can_view_project_tasks(db: Session, user: User, project: Project) -> bool:
    role_val = _role_value(user)
    if role_val in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        return True
    if role_val == UserRole.CLIENT.value:
        return user.client_id is not None and project.client_id == user.client_id  # type: ignore
    if role_val == UserRole.TEAM_MEMBER.value:
        return _is_member_of_project(db, user.id, project.id)  # type: ignore
    return False


@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    payload: TaskCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    role_val = _role_value(current_user)
    if role_val not in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Admin or Manager can create tasks.",
        )

    project = db.query(Project).filter(Project.id == payload.project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    assignee: User | None = None
    if payload.assignee_id is not None:
        assignee = db.query(User).filter(User.id == payload.assignee_id).first()
        if not assignee:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignee user not found")

    task = Task(
        project_id=payload.project_id,
        assignee_id=payload.assignee_id,
        title=payload.title.strip(),
        description=payload.description,
        status=payload.status,
        priority=payload.priority,
        due_date=payload.due_date,
    )
    db.add(task)
    db.flush()

    db.add(
        ActivityLog(
            actor_id=current_user.id,
            event_type="task_created",
            entity_type="task",
            entity_id=task.id,
            details={
                "project_id": task.project_id,
                "title": task.title,
                "status": task.status.value,
                "assignee_id": task.assignee_id,
            },
        )
    )

    if task.assignee_id is not None:
        db.add(
            Notification(
                user_id=task.assignee_id,
                title="New Task Assigned",
                body=f"You were assigned '{task.title}' in project '{project.name}'.",
                is_read=False,
            )
        )

    db.commit()
    db.refresh(task)

    if assignee and assignee.email:  # type: ignore
        display_name = getattr(assignee, "full_name", None) or getattr(assignee, "name", None) or assignee.email
        send_email_notification(
            to_email=assignee.email,  # type: ignore
            subject=f"New Task Assigned: {task.title}",
            body=(
                f"Hello {display_name},\n\n"
                f"You were assigned task '{task.title}' in project '{project.name}'."
            ),
        )

    return task


@router.get("", response_model=TaskListResponse)
def list_tasks(
    q: str | None = Query(default=None, description="Search by task title or description"),
    project_id: int | None = Query(default=None, gt=0),
    assignee_id: int | None = Query(default=None, gt=0),
    status_filter: TaskStatus | None = Query(default=None, alias="status"),
    priority_filter: PriorityLevel | None = Query(default=None, alias="priority"),
    due_filter: Literal["overdue", "due_soon"] | None = Query(
        default=None,
        description="Filter tasks that are overdue or due within the next 3 days",
    ),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    role_val = _role_value(current_user)
    query = db.query(Task)

    if role_val == UserRole.CLIENT.value:
        if not current_user.client_id:  # type: ignore
            return TaskListResponse(items=[], total=0, skip=skip, limit=limit)
        query = query.join(Project, Project.id == Task.project_id).filter(
            Project.client_id == current_user.client_id
        )
    elif role_val == UserRole.TEAM_MEMBER.value:
        member_project_ids = [
            row[0]
            for row in db.query(ProjectMember.project_id)
            .filter(ProjectMember.user_id == current_user.id)
            .all()
        ]
        if not member_project_ids:
            return TaskListResponse(items=[], total=0, skip=skip, limit=limit)
        query = query.filter(Task.project_id.in_(member_project_ids))
    elif role_val not in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    if project_id is not None:
        query = query.filter(Task.project_id == project_id)
    if assignee_id is not None:
        query = query.filter(Task.assignee_id == assignee_id)
    if status_filter is not None:
        query = query.filter(Task.status == status_filter)
    if priority_filter is not None:
        query = query.filter(Task.priority == priority_filter)

    today = date.today()
    if due_filter == "overdue":
        query = query.filter(
            Task.due_date.is_not(None),
            Task.due_date < today,
            Task.status != TaskStatus.DONE,
        )
    elif due_filter == "due_soon":
        query = query.filter(
            Task.due_date.is_not(None),
            Task.due_date >= today,
            Task.due_date <= today + timedelta(days=3),
            Task.status != TaskStatus.DONE,
        )

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Task.title.ilike(pattern),
                Task.description.ilike(pattern),
            )
        )

    total = query.count()
    items = query.order_by(Task.created_at.desc()).offset(skip).limit(limit).all()
    return TaskListResponse(items=items, total=total, skip=skip, limit=limit)  # type: ignore


@router.get("/{task_id}", response_model=TaskResponse)
def get_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    project = db.query(Project).filter(Project.id == task.project_id).first()
    if not project or not _can_view_project_tasks(db, current_user, project):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    return task


@router.patch("/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: int,
    payload: TaskUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    role_val = _role_value(current_user)
    data = payload.model_dump(exclude_unset=True)
    changes: dict[str, dict[str, object]] = {}
    old_assignee = task.assignee_id

    if role_val in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        if "assignee_id" in data:
            if data["assignee_id"] is not None:
                assignee = db.query(User).filter(User.id == data["assignee_id"]).first()
                if not assignee:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignee user not found")
            if task.assignee_id != data["assignee_id"]:
                changes["assignee_id"] = {"from": task.assignee_id, "to": data["assignee_id"]}
            task.assignee_id = data["assignee_id"]  # type: ignore

        if "title" in data and data["title"] is not None and task.title != data["title"].strip():
            changes["title"] = {"from": task.title, "to": data["title"].strip()}
            task.title = data["title"].strip()

        if "description" in data and task.description != data["description"]:
            changes["description"] = {"updated": True}
            task.description = data["description"]

        if "status" in data and data["status"] is not None and task.status != data["status"]:
            changes["status"] = {"from": task.status.value, "to": data["status"].value}
            task.status = data["status"]

        if "priority" in data and data["priority"] is not None and task.priority != data["priority"]:
            changes["priority"] = {"from": task.priority.value, "to": data["priority"].value}
            task.priority = data["priority"]

        if "due_date" in data and task.due_date != data["due_date"]:
            changes["due_date"] = {
                "from": str(task.due_date) if task.due_date else None,  # type: ignore
                "to": str(data["due_date"]) if data["due_date"] else None,
            }
            task.due_date = data["due_date"]

    elif role_val == UserRole.TEAM_MEMBER.value:
        if task.assignee_id != current_user.id:  # type: ignore
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Team members can only update tasks assigned to them.",
            )
        allowed_keys = {"status", "description"}
        if not set(data.keys()).issubset(allowed_keys):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Team members can only update task status or description.",
            )
        if "status" in data and data["status"] is not None and task.status != data["status"]:
            changes["status"] = {"from": task.status.value, "to": data["status"].value}
            task.status = data["status"]
        if "description" in data and task.description != data["description"]:
            changes["description"] = {"updated": True}
            task.description = data["description"]

    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Clients cannot modify tasks.",
        )

    if changes:
        db.add(
            ActivityLog(
                actor_id=current_user.id,
                event_type="task_updated",
                entity_type="task",
                entity_id=task.id,
                details=changes,
            )
        )

    new_assignee: User | None = None
    project_name = f"#{task.project_id}"
    if task.assignee_id is not None and task.assignee_id != old_assignee:  # type: ignore
        new_assignee = db.query(User).filter(User.id == task.assignee_id).first()
        project = db.query(Project).filter(Project.id == task.project_id).first()
        if project:
            project_name = project.name

        db.add(
            Notification(
                user_id=task.assignee_id,
                title="Task Reassigned",
                body=f"You were assigned '{task.title}'.",
                is_read=False,
            )
        )

    db.commit()
    db.refresh(task)

    if new_assignee and new_assignee.email:  # type: ignore
        display_name = getattr(new_assignee, "full_name", None) or getattr(new_assignee, "name", None) or new_assignee.email
        send_email_notification(
            to_email=new_assignee.email,  # type: ignore
            subject=f"Task Assigned: {task.title}",
            body=(
                f"Hello {display_name},\n\n"
                f"You have been assigned task '{task.title}' in project '{project_name}'."
            ),
        )

    return task


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    role_val = _role_value(current_user)
    if role_val not in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Admin or Manager can delete tasks.",
        )

    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    db.add(
        ActivityLog(
            actor_id=current_user.id,
            event_type="task_deleted",
            entity_type="task",
            entity_id=task.id,
            details={"title": task.title, "project_id": task.project_id},
        )
    )
    db.delete(task)
    db.commit()
    return None