from datetime import date, timedelta
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.dependencies.auth_deps import get_current_user
from app.models import (
    Client,
    Notification,
    Project,
    ProjectMember,
    Task,
    TaskStatus,
    User,
    UserRole,
)

router = APIRouter(prefix="/api/v1/dashboard", tags=["Dashboard"])


class DashboardSummaryResponse(BaseModel):
    role: str
    total_clients: int
    active_clients: int
    total_projects: int
    projects_by_status: dict[str, int]
    total_tasks: int
    tasks_by_status: dict[str, int]
    overdue_tasks: int
    due_soon_tasks: int
    unread_notifications: int


def _role_value(user: User) -> str:
    return user.role_name.value if hasattr(user.role_name, "value") else str(user.role_name)


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    role_val = _role_value(current_user)
    today = date.today()
    soon_limit = today + timedelta(days=3)

    client_query = db.query(Client)
    project_query = db.query(Project)
    task_query = db.query(Task)

    if role_val == UserRole.CLIENT.value:
        if not current_user.client_id:  #type:ignore
            return DashboardSummaryResponse(
                role=role_val,
                total_clients=0,
                active_clients=0,
                total_projects=0,
                projects_by_status={},
                total_tasks=0,
                tasks_by_status={},
                overdue_tasks=0,
                due_soon_tasks=0,
                unread_notifications=0
            )
        client_query = client_query.filter(Client.id == current_user.client_id)
        project_query = project_query.filter(Project.client_id == current_user.client_id)
        task_query = task_query.join(Project, Project.id == Task.project_id).filter(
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
            unread_count = (
                db.query(func.count(Notification.id))
                .filter(Notification.user_id == current_user.id, Notification.is_read.is_(False))
                .scalar()
                or 0
            )
            return DashboardSummaryResponse(
                role=role_val,
                total_clients=0,
                active_clients=0,
                total_projects=0,
                projects_by_status={},
                total_tasks=0,
                tasks_by_status={},
                overdue_tasks=0,
                due_soon_tasks=0,
                unread_notifications=unread_count,
            )
        member_client_ids = [
            row[0]
            for row in db.query(Project.client_id)
            .filter(Project.id.in_(member_project_ids))
            .distinct()
            .all()
        ]
        
        # client management 
        client_query = client_query.filter(Client.id.in_(member_client_ids))
        project_query = project_query.filter(Project.id.in_(member_project_ids))
        task_query = task_query.filter(Task.project_id.in_(member_project_ids))
    elif role_val not in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    total_clients = client_query.count()
    active_clients = client_query.filter(Client.status == "active").count()

    projects_list = project_query.all()
    total_projects = len(projects_list)
    projects_by_status: dict[str, int] = {}
    for proj in projects_list:
        key = proj.status.value if hasattr(proj.status, "value") else str(proj.status)
        projects_by_status[key] = projects_by_status.get(key, 0) + 1

    tasks_list = task_query.all()
    total_tasks = len(tasks_list)
    tasks_by_status: dict[str, int] = {}
    overdue_tasks = 0
    due_soon_tasks = 0

    for t in tasks_list:
        s_key = t.status.value if hasattr(t.status, "value") else str(t.status)
        tasks_by_status[s_key] = tasks_by_status.get(s_key, 0) + 1
        if t.due_date is not None and t.status != TaskStatus.DONE: #type:ignore
            if t.due_date < today: #type:ignore
                overdue_tasks += 1
            elif t.due_date <= soon_limit: #type:ignore
                due_soon_tasks += 1

    unread_notifications = (
        db.query(func.count(Notification.id))
        .filter(Notification.user_id == current_user.id, Notification.is_read.is_(False))
        .scalar()
        or 0
    )
    # dashboard per view 

    return DashboardSummaryResponse(
        role=role_val,
        total_clients=total_clients,
        active_clients=active_clients,
        total_projects=total_projects,
        projects_by_status=projects_by_status,
        total_tasks=total_tasks,
        tasks_by_status=tasks_by_status,
        overdue_tasks=overdue_tasks,
        due_soon_tasks=due_soon_tasks,
        unread_notifications=unread_notifications,
    )