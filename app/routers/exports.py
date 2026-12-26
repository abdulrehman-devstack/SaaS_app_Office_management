import csv
import io
from datetime import date, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.dependencies.auth_deps import get_current_user
from app.models import Client, Project, ProjectMember, Task, TaskStatus, User, UserRole

router = APIRouter(prefix="/api/v1/exports", tags=["Exports"])


def _role_value(user: User) -> str:
    return user.role_name.value if hasattr(user.role_name, "value") else str(user.role_name)


def _scoped_projects_query(db: Session, user: User):
    role_val = _role_value(user)
    query = db.query(Project)
    if role_val == UserRole.CLIENT.value:
        if not user.client_id:#type:ignore
            return query.filter(False)#type:ignore
        return query.filter(Project.client_id == user.client_id)
    if role_val == UserRole.TEAM_MEMBER.value:
        member_ids = [
            row[0]
            for row in db.query(ProjectMember.project_id)
            .filter(ProjectMember.user_id == user.id)
            .all()
        ]
        if not member_ids:
            return query.filter(False)#type:ignore
        return query.filter(Project.id.in_(member_ids))
    if role_val in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        return query
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")


# role ke hissab se data 

def _scoped_tasks_query(db: Session, user: User):
    role_val = _role_value(user)
    query = db.query(Task)
    if role_val == UserRole.CLIENT.value:
        if not user.client_id: #type:ignore
            return query.filter(False) #type:ignore
        return query.join(Project, Project.id == Task.project_id).filter(
            Project.client_id == user.client_id
        )
    if role_val == UserRole.TEAM_MEMBER.value:
        member_ids = [
            row[0]
            for row in db.query(ProjectMember.project_id)
            .filter(ProjectMember.user_id == user.id)
            .all()
        ]
        if not member_ids:
            return query.filter(False)#type:ignore
        return query.filter(Task.project_id.in_(member_ids))
    if role_val in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        return query
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

# csv mai task 

@router.get("/tasks.csv")
def export_tasks_csv(
    project_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = _scoped_tasks_query(db, current_user)
    if project_id is not None:
        query = query.filter(Task.project_id == project_id)

    tasks = query.order_by(Task.id.asc()).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "project_id", "assignee_id", "title", "status", "priority", "due_date"])

    for t in tasks:
        writer.writerow([
            t.id,
            t.project_id,
            t.assignee_id,
            t.title,
            t.status.value if hasattr(t.status, "value") else str(t.status),
            t.priority.value if hasattr(t.priority, "value") else str(t.priority),
            str(t.due_date) if t.due_date else "", #type:ignore
        ])

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="tasks_export.csv"'},
    )


@router.get("/projects.csv")
def export_projects_csv(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    projects = _scoped_projects_query(db, current_user).order_by(Project.id.asc()).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "client_id", "name", "status", "priority", "start_date", "due_date"])

    for p in projects:
        writer.writerow([
            p.id,
            p.client_id,
            p.name,
            p.status.value if hasattr(p.status, "value") else str(p.status),
            p.priority.value if hasattr(p.priority, "value") else str(p.priority),
            str(p.start_date) if p.start_date else "", #type:ignore
            str(p.due_date) if p.due_date else "", #type:ignore
        ])

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="projects_export.csv"'},
    )


@router.get("/summary.pdf")
def export_summary_pdf(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas
    except ImportError:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="PDF export requires 'reportlab' to be installed in the virtual environment.",
        )

    role_val = _role_value(current_user)
    today = date.today()
    soon_limit = today + timedelta(days=3)

    projects = _scoped_projects_query(db, current_user).all()
    tasks = _scoped_tasks_query(db, current_user).all()

    if role_val in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        clients_count = db.query(Client).count()
    elif role_val == UserRole.CLIENT.value and current_user.client_id: #type:ignore
        clients_count = 1
    else:
        client_ids = {p.client_id for p in projects if p.client_id is not None}
        clients_count = len(client_ids)

    overdue_count = sum(
        1
        for t in tasks
        if t.due_date is not None and t.status != TaskStatus.DONE and t.due_date < today #type:ignore
    )
    due_soon_count = sum(
        1
        for t in tasks
        if t.due_date is not None#type:ignore
        and t.status != TaskStatus.DONE     
        and today <= t.due_date <= soon_limit
    )

    pdf_buf = io.BytesIO()
    c = canvas.Canvas(pdf_buf, pagesize=letter)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(50, 740, "Workspace Summary Report")

    c.setFont("Helvetica", 11)
    lines = [
        f"User: {current_user.email} (Role: {role_val})",
        f"Generated Date: {today}",
        f"Accessible Clients: {clients_count}",
        f"Accessible Projects: {len(projects)}",
        f"Accessible Tasks: {len(tasks)}",
        f"Overdue Tasks: {overdue_count}",
        f"Due Soon Tasks (<= 3 days): {due_soon_count}",
    ]
    y = 705
    for line in lines:
        c.drawString(50, y, line)
        y -= 24

    c.save()
    pdf_buf.seek(0)
    return StreamingResponse(
        pdf_buf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="workspace_summary.pdf"'},
    )
@router.get("/summary.xlsx")
def export_summary_xlsx(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        from openpyxl import Workbook
    except ImportError:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Excel export requires 'openpyxl' to be installed.",
        )

    wb = Workbook()
    ws_projects = wb.active
    if ws_projects is None:
        ws_projects = wb.create_sheet("Projects")
    else:
        ws_projects.title = "Projects"

    ws_projects.append(["ID", "Client ID", "Name", "Status", "Priority", "Start Date", "Due Date"])
    for p in _scoped_projects_query(db, current_user).order_by(Project.id.asc()).all():
        start_val = getattr(p, "start_date", None)
        due_val = getattr(p, "due_date", None)
        ws_projects.append([
            p.id,
            p.client_id,
            p.name,
            p.status.value if hasattr(p.status, "value") else str(p.status),
            p.priority.value if hasattr(p.priority, "value") else str(p.priority),
            str(start_val) if start_val is not None else "",
            str(due_val) if due_val is not None else "",
        ])

    ws_tasks = wb.create_sheet("Tasks")
    ws_tasks.append(["ID", "Project ID", "Assignee ID", "Title", "Status", "Priority", "Due Date"])
    for t in _scoped_tasks_query(db, current_user).order_by(Task.id.asc()).all():
        due_val = getattr(t, "due_date", None)
        ws_tasks.append([
            t.id,
            t.project_id,
            t.assignee_id,
            t.title,
            t.status.value if hasattr(t.status, "value") else str(t.status),
            t.priority.value if hasattr(t.priority, "value") else str(t.priority),
            str(due_val) if due_val is not None else "",
        ])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="workspace_summary.xlsx"'},
    )