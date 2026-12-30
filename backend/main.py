"""MediaFlow Pro - FastAPI Application Entrypoint."""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from backend.config import BASE_DIR, get_settings
from backend.database import SessionLocal, engine, init_db
from backend.models import DownloadJob
from backend.routes import admin, auth, history, media
from backend.schemas.schemas import HealthResponse
from backend.services.job_manager import cleanup_expired_files, seed_initial_data
from backend.services.media_service import YTDLP_AVAILABLE
from backend.services.ws_manager import ws_manager
from backend.utils.helpers import check_ffmpeg
from backend.utils.rate_limiter import RateLimitMiddleware
from backend.utils.security_headers import MaxBodySizeMiddleware, SecurityHeadersMiddleware


FRONTEND_DIR = BASE_DIR / "frontend"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Startup & shutdown lifecycle hooks."""
    settings.validate_production_security()
    ws_manager.set_loop(asyncio.get_running_loop())
    init_db()
    with SessionLocal() as db:
        seed_initial_data(db)
    cleanup_expired_files()
    yield


settings = get_settings()
is_prod = settings.APP_ENV.lower() == "production" and not settings.DEBUG

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "Modern full-stack media processing API for authorized audio/video "
        "inspection, conversion (FFmpeg), and download management."
    ),
    docs_url=None if is_prod else "/docs",
    redoc_url=None if is_prod else "/redoc",
    openapi_url=None if is_prod else "/openapi.json",
    lifespan=lifespan,
)

# Security & Rate Limiting Middleware
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(MaxBodySizeMiddleware)
app.add_middleware(RateLimitMiddleware)
if settings.allowed_host_list != ["*"]:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# Register API Routers
app.include_router(media.router)
app.include_router(history.router)
app.include_router(auth.router)
app.include_router(admin.router)


@app.get("/api/health", response_model=HealthResponse, tags=["System"])
def health_check():
    """Return service health, database connectivity, FFmpeg, and yt-dlp status."""
    db_status = "connected"
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        db_status = "error"

    ffmpeg_ok, ffmpeg_ver = check_ffmpeg()
    return HealthResponse(
        status="ok" if db_status == "connected" else "degraded",
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        database=db_status,
        ffmpeg_available=ffmpeg_ok,
        ffmpeg_version=ffmpeg_ver,
        ytdlp_available=YTDLP_AVAILABLE,
        queue_mode="celery+redis" if settings.USE_CELERY else "async-threadpool",
        timestamp=datetime.now(timezone.utc),
    )


@app.websocket("/ws/jobs/{job_id}")
async def job_progress_websocket(websocket: WebSocket, job_id: str):
    """Stream live job progress updates over WebSocket."""
    await ws_manager.connect(job_id, websocket)
    try:
        # Send current snapshot immediately on connect.
        with SessionLocal() as db:
            job = db.get(DownloadJob, job_id)
            if job:
                await websocket.send_json(
                    {
                        "job_id": job.id,
                        "status": job.status,
                        "progress": round(job.progress, 1),
                        "status_message": job.status_message,
                        "error_message": job.error_message,
                        "file_name": job.file_name,
                        "file_size_bytes": job.file_size_bytes,
                        "download_url": (
                            f"/api/download/{job.id}/file" if job.status == "completed" else None
                        ),
                    }
                )
        while True:
            # Keep connection open; client may send ping messages.
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(job_id, websocket)
    except Exception:
        ws_manager.disconnect(job_id, websocket)


# Mount frontend static assets (CSS, JS, images) and serve HTML pages cleanly.
if FRONTEND_DIR.exists():
    for sub in ("css", "js", "assets"):
        sub_path = FRONTEND_DIR / sub
        sub_path.mkdir(parents=True, exist_ok=True)
        app.mount(f"/{sub}", StaticFiles(directory=str(sub_path)), name=sub)

    @app.get("/", include_in_schema=False)
    def serve_index():
        return FileResponse(str(FRONTEND_DIR / "index.html"))

    @app.get("/{page_name}.html", include_in_schema=False)
    def serve_html_page(page_name: str):
        safe_page = Path(page_name).name
        target = FRONTEND_DIR / f"{safe_page}.html"
        if target.exists() and target.is_file():
            return FileResponse(str(target))
        return FileResponse(str(FRONTEND_DIR / "index.html"))
