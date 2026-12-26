from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.dependencies.auth_deps import get_current_user
from app.models import (
    ActivityLog,
    Comment,
    Notification,
    Project,
    ProjectMember,
    Task,
    User,
    UserRole,
)
from app.schemas.collaboration import (
    ActivityLogResponse,
    CommentCreate,
    CommentResponse,
    NotificationResponse,
)

router = APIRouter(prefix="/api/v1", tags=["Comments, Activity & Notifications"])

# team member ko add karna 

def _role_value(user: User) -> str:
    return user.role_name.value if hasattr(user.role_name, "value") else str(user.role_name)


def _can_access_project(db: Session, user: User, project: Project) -> bool:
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


@router.post("/comments", response_model=CommentResponse, status_code=status.HTTP_201_CREATED)
def create_comment(
    payload: CommentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if payload.project_id is None and payload.task_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either project_id or task_id must be provided.",
        )

    target_project: Project | None = None
    if payload.task_id is not None:
        task = db.query(Task).filter(Task.id == payload.task_id).first()
        if not task:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
        target_project = db.query(Project).filter(Project.id == task.project_id).first()
        if payload.project_id is not None and payload.project_id != task.project_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="task_id does not belong to the given project_id.",
            )
    else:
        target_project = db.query(Project).filter(Project.id == payload.project_id).first()

    if not target_project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    if not _can_access_project(db, current_user, target_project):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    role_val = _role_value(current_user)
    visibility = payload.visibility
    if role_val == UserRole.CLIENT.value:
        visibility = "client"

    comment = Comment(
        author_id=current_user.id,
        project_id=target_project.id if payload.project_id is not None or payload.task_id is None else None,
        task_id=payload.task_id,
        body=payload.body.strip(),
        visibility=visibility,
    )
    if comment.project_id is None and payload.project_id is not None:
        comment.project_id = payload.project_id #type:ignore

    db.add(comment)
    db.flush()

    db.add(
        ActivityLog(
            actor_id=current_user.id,
            event_type="comment_created",
            entity_type="task" if payload.task_id else "project",
            entity_id=payload.task_id if payload.task_id else target_project.id,
            details={"comment_id": comment.id, "visibility": visibility},
        )
    )
    db.commit()
    db.refresh(comment)
    return comment


@router.get("/comments", response_model=list[CommentResponse])
def list_comments(
    project_id: int | None = Query(default=None, gt=0),
    task_id: int | None = Query(default=None, gt=0),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Comment)

    if task_id is not None:
        task = db.query(Task).filter(Task.id == task_id).first()
        if not task:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
        project = db.query(Project).filter(Project.id == task.project_id).first()
        if not project or not _can_access_project(db, current_user, project):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
        query = query.filter(Comment.task_id == task_id)

    if project_id is not None:
        project = db.query(Project).filter(Project.id == project_id).first()
        if not project or not _can_access_project(db, current_user, project):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
        project_task_ids = [row[0] for row in db.query(Task.id).filter(Task.project_id == project_id).all()]
        if project_task_ids:
            query = query.filter((Comment.project_id == project_id) | (Comment.task_id.in_(project_task_ids)))
        else:
            query = query.filter(Comment.project_id == project_id)
            
            # client id or project ka reference 

    role_val = _role_value(current_user)
    if role_val == UserRole.CLIENT.value:
        if not current_user.client_id: #type:ignore
            return []
        allowed_project_ids = [
            row[0] for row in db.query(Project.id).filter(Project.client_id == current_user.client_id).all()
        ]
        allowed_task_ids = [
            row[0] for row in db.query(Task.id).filter(Task.project_id.in_(allowed_project_ids)).all()
        ]
        query = query.filter(
            Comment.visibility == "client",
            ((Comment.project_id.in_(allowed_project_ids)) | (Comment.task_id.in_(allowed_task_ids))),
        )
    elif role_val == UserRole.TEAM_MEMBER.value:
        member_project_ids = [
            row[0] for row in db.query(ProjectMember.project_id).filter(ProjectMember.user_id == current_user.id).all()
        ]
        member_task_ids = [
            row[0] for row in db.query(Task.id).filter(Task.project_id.in_(member_project_ids)).all()
        ]
        query = query.filter(
            ((Comment.project_id.in_(member_project_ids)) | (Comment.task_id.in_(member_task_ids)))
        )

    return query.order_by(Comment.created_at.desc()).offset(skip).limit(limit).all()


@router.get("/activity-logs", response_model=list[ActivityLogResponse])
def list_activity_logs(
    entity_type: str | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if _role_value(current_user) not in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Admin or Manager can view activity logs.",
        )

    query = db.query(ActivityLog)
    if entity_type:
        query = query.filter(ActivityLog.entity_type == entity_type.strip())

    return query.order_by(ActivityLog.created_at.desc()).offset(skip).limit(limit).all()


@router.get("/notifications", response_model=list[NotificationResponse])
def list_notifications(
    unread_only: bool = Query(default=False),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Notification).filter(Notification.user_id == current_user.id)
    if unread_only:
        query = query.filter(Notification.is_read.is_(False))
    return query.order_by(Notification.created_at.desc()).offset(skip).limit(limit).all()


@router.patch("/notifications/{notification_id}/read", response_model=NotificationResponse)
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    notification = (
        db.query(Notification)
        .filter(Notification.id == notification_id, Notification.user_id == current_user.id)
        .first()
    )
    if not notification:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")

    if not notification.is_read:#type:ignore
        notification.is_read = True#type:ignore
        notification.read_at = datetime.now(timezone.utc) #type:ignore
        db.commit()
        db.refresh(notification)

    return notification