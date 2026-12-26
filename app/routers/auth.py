from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from jose import ExpiredSignatureError, JWTError, jwt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limit import enforce_login_rate_limit
from app.core.security import (
    create_access_token,
    create_refresh_token,
    create_reset_token,
    decode_refresh_token,
    hash_password,
    send_reset_email,
    verify_password,
)
from app.db.session import get_db
from app.dependencies.auth_deps import get_current_user, oauth2_scheme
from app.models.user import Role, TokenBlacklist, User, UserRole
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    RefreshTokenRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserResponse,
)

app = APIRouter(prefix="/auth", tags=["Authentication"])


def _get_or_create_role(db: Session, role_enum: UserRole) -> Role:
    role_obj = db.query(Role).filter(Role.name == role_enum.value).first()
    if not role_obj:
        role_obj = Role(name=role_enum.value)
        db.add(role_obj)
        db.commit()
        db.refresh(role_obj)
    return role_obj


@app.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == payload.email.lower().strip()).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

    # Public registration assigns safe default role; Admin assigns/changes roles in user management
    role_obj = _get_or_create_role(db, UserRole.TEAM_MEMBER)

    new_user = User(
        name=payload.name.strip(),
        email=payload.email.lower().strip(),
        password_hash=hash_password(payload.password),
        role_id=role_obj.id,
        role_name=UserRole.TEAM_MEMBER,
        is_active=True,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


@app.post("/login", response_model=TokenResponse)
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
    _: None = Depends(enforce_login_rate_limit),
):
    identifier = form_data.username.strip().lower()
    user_obj = db.query(User).filter(User.email == identifier).first()

    if not user_obj or not verify_password(form_data.password, user_obj.password_hash):  # type: ignore
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user_obj.is_active:  # type: ignore
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive. Contact an administrator.",
        )

    token_payload = {"sub": str(user_obj.id), "role": user_obj.role_name.value}
    return TokenResponse(
        access_token=create_access_token(token_payload),
        refresh_token=create_refresh_token(token_payload),
    )


@app.get("/me", response_model=UserResponse)
def read_current_user(current_user: User = Depends(get_current_user)):
    return current_user


@app.post("/refresh", response_model=TokenResponse)
def refresh_tokens(payload: RefreshTokenRequest, db: Session = Depends(get_db)):
    try:
        decoded = decode_refresh_token(payload.refresh_token)
        user_id = decoded.get("sub")
        if not user_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    except ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired")
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    try:
        user_pk = int(user_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    user_obj = db.query(User).filter(User.id == user_pk, User.is_active.is_(True)).first()
    if not user_obj:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")

    token_payload = {"sub": str(user_obj.id), "role": user_obj.role_name.value}
    return TokenResponse(
        access_token=create_access_token(token_payload),
        refresh_token=create_refresh_token(token_payload),
    )


@app.post("/logout")
def logout(
    token: str = Depends(oauth2_scheme),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        unverified = jwt.get_unverified_claims(token)
        exp_ts = unverified.get("exp")
        expires_at = (
            datetime.fromtimestamp(exp_ts, tz=timezone.utc)
            if exp_ts
            else datetime.now(timezone.utc)
        )
    except JWTError:
        expires_at = datetime.now(timezone.utc)

    already_blacklisted = db.query(TokenBlacklist).filter(TokenBlacklist.token == token).first()
    if not already_blacklisted:
        db.add(TokenBlacklist(token=token, expires_at=expires_at))
        db.commit()

    return {"message": "Logged out successfully"}


@app.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    user_obj = db.query(User).filter(User.email == payload.email.lower().strip()).first()
    # Avoid leaking whether an email exists while still sending when found
    if user_obj:
        reset_token = create_reset_token(user_obj.email)  # type: ignore
        try:
            sent = send_reset_email(user_obj.email, reset_token)  # type: ignore
        except Exception:
            sent = False
        if not sent:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Unable to send reset email right now",
            )
    return {"message": "If that email is registered, a reset link has been sent."}


@app.post("/reset-password")
def reset_password_with_token(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    raw_token = payload.token.split("?token=")[1] if "?token=" in payload.token else payload.token
    try:
        decoded = jwt.decode(raw_token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        if decoded.get("type") != "reset_password":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type")
        email = decoded.get("sub")
    except ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Reset token expired")
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid reset token")

    user_obj = db.query(User).filter(User.email == email).first()
    if not user_obj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    user_obj.password_hash = hash_password(payload.new_password)  # type: ignore
    db.commit()
    return {"message": "Password reset successful"}


@app.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.old_password, current_user.password_hash):  # type: ignore
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Incorrect current password")

    current_user.password_hash = hash_password(payload.new_password)  # type: ignore
    db.commit()
    return {"message": "Password updated successfully"}