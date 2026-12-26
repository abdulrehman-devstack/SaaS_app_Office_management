from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.dependencies.auth_deps import get_current_user
from app.models import Client, Role, User, UserRole

router = APIRouter(prefix="/api/v1/users", tags=["Users"])


@router.patch("/{user_id}/role", status_code=status.HTTP_200_OK)
def update_user_role(
    user_id: int,
    new_role: UserRole,
    client_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    current_role = (
        current_user.role_name.value
        if hasattr(current_user.role_name, "value")
        else str(current_user.role_name)
    )
    if current_role != UserRole.ADMIN.value:  # type: ignore
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Admin can change roles.",
        )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )

    role_row = db.query(Role).filter(Role.name == new_role.value).first()
    if not role_row:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Role not configured in DB.",
        )

    if new_role == UserRole.CLIENT:
        if client_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="client_id is required when assigning the client role.",
            )
        client_row = db.query(Client).filter(Client.id == client_id).first()
        if not client_row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Client not found.",
            )
        setattr(user, "client_id", client_row.id)  # type: ignore
    else:
        setattr(user, "client_id", None)  # type: ignore

    setattr(user, "role_name", new_role)
    setattr(user, "role_id", role_row.id)
    db.commit()
    db.refresh(user)

    return {
        "id": user.id,
        "email": user.email,
        "role": user.role_name.value,
        "client_id": user.client_id,
    }