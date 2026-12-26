from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.security import hash_password
from app.models import Role, User, UserRole


def _get_or_create_role(db: Session, role_enum: UserRole) -> Role:
    role_row = db.query(Role).filter(Role.name == role_enum.value).first()
    if not role_row:
        role_row = Role(name=role_enum.value)
        db.add(role_row)
        db.flush()
    return role_row


def bootstrap_first_admin(db: Session) -> None:
    if not settings.BOOTSTRAP_ADMIN_EMAIL or not settings.BOOTSTRAP_ADMIN_PASSWORD:
        return

    existing_admin = db.query(User).filter(User.role_name == UserRole.ADMIN).first()
    if existing_admin:
        return

    admin_role = _get_or_create_role(db, UserRole.ADMIN)
    email = settings.BOOTSTRAP_ADMIN_EMAIL.strip().lower()
    existing_user = db.query(User).filter(User.email == email).first()

    if existing_user:
        setattr(existing_user, "role_name", UserRole.ADMIN)
        setattr(existing_user, "role_id", admin_role.id)
        db.commit()
        return

    admin_user = User(
        name=settings.BOOTSTRAP_ADMIN_NAME,
        email=email,
        password_hash=hash_password(settings.BOOTSTRAP_ADMIN_PASSWORD),
        role_id=admin_role.id,
        role_name=UserRole.ADMIN,
        is_active=True,
    )
    db.add(admin_user)
    db.commit()