import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from app.core.config import settings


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
    use_tls = str(getattr(settings, "SMTP_TLS", getattr(settings, "MAIL_USE_TLS", True))).lower() == "true"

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
        <p>Reset your password: <a href="{reset_link}">{reset_link}</a></p>
      </body>
    </html>
    """
    message.attach(MIMEText(html, "html"))

    with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
        if use_tls:
            server.starttls()
        if smtp_user and smtp_password:
            server.login(smtp_user, smtp_password)
        server.sendmail(smtp_from, recipient_email, message.as_string())
    return True


def send_email_notification(to_email: str, subject: str, body: str) -> bool:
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
    use_tls = str(getattr(settings, "SMTP_TLS", getattr(settings, "MAIL_USE_TLS", True))).lower() == "true"

    if not smtp_host:
        return False

    message = MIMEMultipart("alternative")
    message["Subject"] = subject
    message["From"] = smtp_from
    message["To"] = to_email
    message.attach(MIMEText(body, "plain"))

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
            if use_tls:
                server.starttls()
            if smtp_user and smtp_password:
                server.login(smtp_user, smtp_password)
            server.sendmail(smtp_from, to_email, message.as_string())
        return True
    except Exception:
        return False