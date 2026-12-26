from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models import Client, Project, ProjectMember, User, UserRole
from app.schemas.client import ClientCreate, ClientListResponse, ClientResponse, ClientUpdate

# auth dept se dependency ka use 
from app.dependencies.auth_deps import get_current_user

router = APIRouter(prefix="/api/v1/clients", tags=["Clients"])


def _ensure_staff_can_manage(user: User) -> None:
    role_val = user.role_name.value if hasattr(user.role_name, "value") else str(user.role_name)
    if role_val not in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Admin or Manager can perform this client action.",
        )


def _can_view_client(db: Session, user: User, client: Client) -> bool:
    role_val = user.role_name.value if hasattr(user.role_name, "value") else str(user.role_name)
    if role_val in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        return True
    if role_val == UserRole.CLIENT.value:
        return user.client_id == client.id #type:ignore
    if role_val == UserRole.TEAM_MEMBER.value:
        return (
            db.query(Project)
            .join(ProjectMember, ProjectMember.project_id == Project.id)
            .filter(Project.client_id == client.id, ProjectMember.user_id == user.id)
            .first()
            is not None
        )
    return False


@router.post("", response_model=ClientResponse, status_code=status.HTTP_201_CREATED)
def create_client(
    payload: ClientCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_staff_can_manage(current_user)
    client = Client(
        name=payload.name.strip(),
        contact_person=payload.contact_person.strip() if payload.contact_person else None,
        email=str(payload.email).lower() if payload.email else None,
        phone=payload.phone.strip() if payload.phone else None,
        status=payload.status,
        notes=payload.notes,
    )
    db.add(client)
    db.commit()
    db.refresh(client)
    return client


@router.get("", response_model=ClientListResponse)
def list_clients(
    q: str | None = Query(default=None, description="Search by name, contact person, or email"),
    status_filter: str | None = Query(default=None, alias="status", pattern="^(active|archived)$"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    role_val = current_user.role_name.value if hasattr(current_user.role_name, "value") else str(current_user.role_name)
    query = db.query(Client)

    if role_val == UserRole.CLIENT.value:
        if not current_user.client_id: #type:ignore
            return ClientListResponse(items=[], total=0, skip=skip, limit=limit)
        query = query.filter(Client.id == current_user.client_id)
    elif role_val == UserRole.TEAM_MEMBER.value:
        client_ids = [
            row[0]
            for row in db.query(Project.client_id)
            .join(ProjectMember, ProjectMember.project_id == Project.id)
            .filter(ProjectMember.user_id == current_user.id)
            .distinct()
            .all()
        ]
        if not client_ids:
            return ClientListResponse(items=[], total=0, skip=skip, limit=limit)
        query = query.filter(Client.id.in_(client_ids))
    elif role_val not in {UserRole.ADMIN.value, UserRole.MANAGER.value}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    if status_filter:
        query = query.filter(Client.status == status_filter)

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Client.name.ilike(pattern),
                Client.contact_person.ilike(pattern),
                Client.email.ilike(pattern),
            )
        )

    total = query.count()
    items = query.order_by(Client.created_at.desc()).offset(skip).limit(limit).all()
    return ClientListResponse(items=items, total=total, skip=skip, limit=limit)#type:ignore


@router.get("/{client_id}", response_model=ClientResponse)
def get_client(
    client_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
    if not _can_view_client(db, current_user, client):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return client


@router.patch("/{client_id}", response_model=ClientResponse)
def update_client(
    client_id: int,
    payload: ClientUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_staff_can_manage(current_user)
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")

    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        client.name = data["name"].strip()
    if "contact_person" in data and data["contact_person"] is not None:
        client.contact_person = data["contact_person"].strip()
    if "email" in data:
        client.email = str(data["email"]).lower() if data["email"] else None #type:ignore
    if "phone" in data and data["phone"] is not None:
        client.phone = data["phone"].strip()
    if "status" in data and data["status"] is not None:
        client.status = data["status"]
    if "notes" in data:
        client.notes = data["notes"]

    db.commit()
    db.refresh(client)
    return client

# client achive karo 

@router.post("/{client_id}/archive", response_model=ClientResponse)
def archive_client(
    client_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_staff_can_manage(current_user)
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")

    client.status = "archived"#type:ignore
    db.commit()
    db.refresh(client)
    return client