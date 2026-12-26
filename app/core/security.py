from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import smtplib
import bcrypt
from jose import JWTError, jwt
from app.core.config import settings


# ashing passworf 


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))


def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire, "type": "access"})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.REFRESH_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire, "type": "refresh"})
    return jwt.encode(to_encode, settings.REFRESH_SECRET_KEY, algorithm=settings.ALGORITHM)


def create_reset_token(email: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=15)
    to_encode = {"sub": email, "type": "reset_password", "exp": expire}
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> dict:
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    if payload.get("type") != "access":
        raise JWTError("Invalid token type")
    return payload


def decode_refresh_token(token: str) -> dict:
    payload = jwt.decode(token, settings.REFRESH_SECRET_KEY, algorithms=[settings.ALGORITHM])
    if payload.get("type") != "refresh":
        raise JWTError("Invalid token type")
    return payload

# generate link for reset password means copy url 
def send_reset_email(recipient_email: str, token: str) -> bool:
    smtp_host = getattr(settings, "SMTP_HOST", None) or getattr(settings, "MAIL_SERVER", "")
    smtp_port = int(getattr(settings, "SMTP_PORT", 0) or getattr(settings, "MAIL_PORT", 587))
    smtp_user = getattr(settings, "SMTP_USER", None) or getattr(settings, "MAIL_USERNAME", "")
    smtp_password = getattr(settings, "SMTP_PASSWORD", None) or getattr(settings, "MAIL_PASSWORD", "")
    smtp_from = (
        getattr(settings, "SMTP_FROM", None)
        or getattr(settings, "MAIL_FROM", None)
        or smtp_user
        or "noreply@saasapp.local"
    )
    use_tls = bool(getattr(settings, "SMTP_TLS", True))

    if not smtp_host:
        return False

    reset_link = f"{settings.FRONTEND_RESET_URL}?token={token}"
    message = MIMEMultipart("alternative")
    message["Subject"] = "Password Reset Request"
    message["From"] = smtp_from
    message["To"] = recipient_email

    html = f"""
    <html>
      <body>
        <h3>Password Reset Request</h3>
        <p>Password reset karne ke liye niche diye gaye link par click karein:</p>
        <a href="{reset_link}">Reset Password</a>
        <p>Yeh link 15 minutes ke liye valid hai.</p>
      </body>
    </html>
    """
    message.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
            if use_tls:
                server.starttls()
            if smtp_user and smtp_password:
                server.login(smtp_user, smtp_password)
            server.sendmail(smtp_from, recipient_email, message.as_string())
        return True
    except Exception:
        return False