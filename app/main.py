from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from app.core.config import settings
from app.db.bootstrap import bootstrap_first_admin
from app.db.session import SessionLocal, engine
from app.models.base import Base
import app.models.user  # noqa: F401
from app.routers import ai, auth, client, collaboration, dashboard, exports, projects, tasks, users

BASE_DIR = Path(__file__).resolve().parent.parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_security()
    if settings.AUTO_CREATE_TABLES:
        Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        bootstrap_first_admin(db)
    finally:
        db.close()

    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/app/login.html")


frontend_dir = BASE_DIR / "Frontend"
if not frontend_dir.is_dir():
    frontend_dir = BASE_DIR / "frontend"
if frontend_dir.is_dir():
    app.mount("/app", StaticFiles(directory=str(frontend_dir), html=True), name="Frontend")


@app.get("/health", tags=["System"])
def health_check():
    return {"status": "ok", "service": settings.PROJECT_NAME}


app.include_router(users.router)
app.include_router(projects.router)
app.include_router(auth.app, prefix=settings.API_V1_PREFIX)
app.include_router(client.router)
app.include_router(ai.router)
app.include_router(tasks.router)
app.include_router(collaboration.router)
app.include_router(dashboard.router)
app.include_router(exports.router)