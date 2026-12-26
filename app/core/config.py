import os
from dotenv import load_dotenv

load_dotenv()

_WEAK_SECRETS = {
    "",
    "change-this-secret-key",
    "change-this-refresh-key",
    "secret",
    "changeme",
}


class Settings:
    PROJECT_NAME: str = os.getenv("PROJECT_NAME", "Business Management SaaS")
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development").lower()
    API_V1_PREFIX: str = os.getenv("API_V1_PREFIX", "/api/v1")

    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./saas_dev.db")
    AUTO_CREATE_TABLES: bool = os.getenv("AUTO_CREATE_TABLES", "false").lower() == "true"

    SECRET_KEY: str = os.getenv("SECRET_KEY", "change-this-secret-key")
    REFRESH_SECRET_KEY: str = os.getenv("REFRESH_SECRET_KEY", "change-this-refresh-key")
    ALGORITHM: str = os.getenv("ALGORITHM", "HS256")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
    REFRESH_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("REFRESH_TOKEN_EXPIRE_MINUTES", "1440"))

    # Centralized CORS origins
    CORS_ORIGINS: list[str] = [
        o.strip()
        for o in os.getenv("CORS_ORIGINS", "http://127.0.0.1:8001,http://localhost:8001").split(",")
        if o.strip()
    ]

    # Single email config mapping   (SMTP_* preferred, MAIL_* fallback)
    SMTP_HOST: str = os.getenv("SMTP_HOST") or os.getenv("MAIL_SERVER", "")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT") or os.getenv("MAIL_PORT", "587"))
    SMTP_USER: str = os.getenv("SMTP_USER") or os.getenv("MAIL_USERNAME", "")
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD") or os.getenv("MAIL_PASSWORD", "")
    SMTP_FROM: str = os.getenv("SMTP_FROM") or os.getenv("MAIL_FROM", "noreply@saasapp.local")
    SMTP_TLS: bool = os.getenv("SMTP_TLS", "True").lower() == "true"

    FRONTEND_RESET_URL: str = os.getenv("FRONTEND_RESET_URL", "http://127.0.0.1:8001/reset-password")

    # Optional first-admin bootstrap (only runs when 0 admins exist)
    BOOTSTRAP_ADMIN_EMAIL: str | None = os.getenv("BOOTSTRAP_ADMIN_EMAIL")
    BOOTSTRAP_ADMIN_PASSWORD: str | None = os.getenv("BOOTSTRAP_ADMIN_PASSWORD")
    BOOTSTRAP_ADMIN_NAME: str = os.getenv("BOOTSTRAP_ADMIN_NAME", "System Admin")

    # AI config
    AI_PROVIDER: str = os.getenv("AI_PROVIDER", "groq")
    GROQ_API_KEY: str | None = os.getenv("GROQ_API_KEY")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
    GROQ_BASE_URL: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1/chat/completions")
    GROQ_TIMEOUT_SECONDS: float = float(os.getenv("GROQ_TIMEOUT_SECONDS", "30"))

    def validate_security(self) -> None:
        if self.ENVIRONMENT in {"prod", "production", "staging"}:
            if self.SECRET_KEY in _WEAK_SECRETS or len(self.SECRET_KEY) < 24:
                raise RuntimeError("Insecure or missing SECRET_KEY for production environment.")
            if self.REFRESH_SECRET_KEY in _WEAK_SECRETS or len(self.REFRESH_SECRET_KEY) < 24:
                raise RuntimeError("Insecure or missing REFRESH_SECRET_KEY for production environment.")


settings = Settings()