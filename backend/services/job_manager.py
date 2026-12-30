"""Background job execution, cancellation, cleanup, and initial DB seeding."""

import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import SessionLocal
from backend.models import (
    AdminUser,
    ApplicationSetting,
    DownloadHistory,
    DownloadJob,
    MediaMetadata,
    User,
)
from backend.services.ffmpeg_service import generate_authorized_sample
from backend.services.media_service import (
    DownloadCancelledError,
    _make_sample_thumbnail,
    download_remote_media,
    fetch_media_info,
)
from backend.services.ws_manager import ws_manager
from backend.utils.helpers import hash_url
from backend.utils.security import hash_password
from backend.utils.validators import (
    SAMPLE_MEDIA_CATALOG,
    ValidatedURL,
    ensure_safe_path,
    sanitize_filename,
)


executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="mediaflow-worker")
_cancel_flags: dict[str, bool] = {}
_cancel_lock = threading.Lock()


def request_job_cancel(job_id: str) -> None:
    with _cancel_lock:
        _cancel_flags[job_id] = True


def _is_job_cancelled(job_id: str) -> bool:
    with _cancel_lock:
        return _cancel_flags.get(job_id, False)


def _clear_cancel_flag(job_id: str) -> None:
    with _cancel_lock:
        _cancel_flags.pop(job_id, None)


def _emit_job_update(job: DownloadJob) -> None:
    ws_manager.broadcast_from_thread(
        job.id,
        {
            "job_id": job.id,
            "status": job.status,
            "progress": round(job.progress, 1),
            "status_message": job.status_message,
            "error_message": job.error_message,
            "file_name": job.file_name,
            "file_size_bytes": job.file_size_bytes,
            "download_url": f"/api/download/{job.id}/file" if job.status == "completed" else None,
        },
    )


def _update_job(
    db: Session,
    job: DownloadJob,
    *,
    status: Optional[str] = None,
    progress: Optional[float] = None,
    message: Optional[str] = None,
    error: Optional[str] = None,
) -> None:
    if status is not None:
        job.status = status
    if progress is not None:
        job.progress = max(0.0, min(100.0, float(progress)))
    if message is not None:
        job.status_message = message[:250]
    if error is not None:
        job.error_message = error[:1000]
    job.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(job)
    _emit_job_update(job)


def create_and_submit_job(
    db: Session,
    validated: ValidatedURL,
    media_type: str,
    output_format: str,
    quality: str,
    user_id: Optional[int],
    client_ip: str,
    authorization_confirmed: bool,
) -> DownloadJob:
    """Create a DownloadJob record and dispatch background processing."""
    job_id = str(uuid.uuid4())
    title = "Pending Media Metadata..."
    creator = validated.source_name
    thumbnail = ""
    duration_seconds = 0
    media_id: Optional[int] = None

    # Use cached metadata if available.
    url_digest = hash_url(validated.url)
    cached = db.scalar(select(MediaMetadata).where(MediaMetadata.url_hash == url_digest))
    if cached:
        title = cached.title
        creator = cached.creator
        thumbnail = cached.thumbnail_url
        duration_seconds = cached.duration_seconds
        media_id = cached.id
    elif validated.is_sample:
        sample = SAMPLE_MEDIA_CATALOG[validated.sample_id]
        title = sample["title"]
        creator = sample["creator"]
        duration_seconds = sample["duration_seconds"]
        thumbnail = _make_sample_thumbnail(title, sample["kind"])

    job = DownloadJob(
        id=job_id,
        user_id=user_id,
        media_id=media_id,
        url=validated.url,
        source_domain=validated.domain,
        media_type=media_type,
        output_format=output_format,
        quality=quality,
        title=title,
        creator=creator,
        thumbnail_url=thumbnail,
        duration_seconds=duration_seconds,
        status="queued",
        progress=2.0,
        status_message="Queued for processing...",
        authorization_confirmed=authorization_confirmed,
        client_ip=client_ip,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    executor.submit(_run_download_job, job_id, validated)
    return job


def _run_download_job(job_id: str, validated: ValidatedURL) -> None:
    """Execute download + conversion inside worker thread."""
    settings = get_settings()
    db = SessionLocal()
    try:
        job = db.get(DownloadJob, job_id)
        if not job:
            return

        if _is_job_cancelled(job_id) or job.cancel_requested:
            _update_job(db, job, status="cancelled", message="Cancelled before start.")
            return

        _update_job(db, job, status="processing", progress=10.0, message="Preparing download pipeline...")

        # Fetch fresh metadata if still placeholder.
        if job.title == "Pending Media Metadata..." and not validated.is_sample:
            try:
                _update_job(db, job, status="processing", progress=12.0, message="Fetching media details...")
                info = fetch_media_info(validated)
                job.title = info.title
                job.creator = info.creator
                job.thumbnail_url = info.thumbnail_url
                job.duration_seconds = info.duration_seconds
                db.commit()
            except Exception as meta_err:
                _update_job(
                    db,
                    job,
                    status="failed",
                    progress=0.0,
                    message="Failed to fetch media info",
                    error=str(meta_err),
                )
                return

        _update_job(db, job, status="processing", progress=15.0, message="Starting media download...")

        safe_stem = f"{job_id}"
        target_dir = settings.media_download_dir(job.media_type)
        output_stem = ensure_safe_path(settings.download_path, target_dir / safe_stem)

        if validated.is_sample:
            # Step-by-step live progress so WebSocket UI feels responsive and real.
            sample = SAMPLE_MEDIA_CATALOG[validated.sample_id]
            for pct, msg in [
                (22.0, "Preparing authorized FFmpeg pipeline..."),
                (45.0, f"Encoding {job.output_format.upper()} ({job.quality}) stream..."),
                (70.0, "Optimizing container headers..."),
            ]:
                if _is_job_cancelled(job_id):
                    raise DownloadCancelledError("Download cancelled by user.")
                _update_job(db, job, status="downloading", progress=pct, message=msg)
                time.sleep(0.35)

            out_file = ensure_safe_path(
                settings.download_path,
                output_stem.with_suffix(f".{job.output_format}"),
            )
            generate_authorized_sample(
                output_path=out_file,
                media_type=job.media_type,
                output_format=job.output_format,
                quality=job.quality,
                duration_seconds=min(10, sample["duration_seconds"]),
            )
        else:
            def _progress_cb(pct: float, msg: str) -> None:
                _update_job(db, job, status="downloading", progress=pct, message=msg)

            out_file = download_remote_media(
                url=validated.url,
                output_stem=output_stem,
                media_type=job.media_type,
                output_format=job.output_format,
                quality=job.quality,
                progress_callback=_progress_cb,
                is_cancelled=lambda: _is_job_cancelled(job_id),
            )

        if _is_job_cancelled(job_id):
            if out_file.exists():
                out_file.unlink(missing_ok=True)
            raise DownloadCancelledError("Download cancelled by user.")

        safe_path = ensure_safe_path(settings.download_path, out_file)
        file_size = safe_path.stat().st_size
        friendly_name = f"{sanitize_filename(job.title)}.{safe_path.suffix.lstrip('.')}"

        job.file_name = friendly_name
        job.file_path = str(safe_path)
        job.file_size_bytes = file_size
        job.completed_at = datetime.now(timezone.utc)
        _update_job(db, job, status="completed", progress=100.0, message="Ready for download!")

        # Record in download_history table.
        history = DownloadHistory(
            user_id=job.user_id,
            job_id=job.id,
            url=job.url,
            source_name=validated.source_name,
            title=job.title,
            creator=job.creator,
            thumbnail_url=job.thumbnail_url,
            media_type=job.media_type,
            output_format=job.output_format,
            quality=job.quality,
            duration_seconds=job.duration_seconds,
            file_size_bytes=file_size,
            file_name=friendly_name,
            status="completed",
        )
        db.add(history)
        db.commit()

    except DownloadCancelledError:
        job = db.get(DownloadJob, job_id)
        if job:
            _update_job(db, job, status="cancelled", message="Download cancelled by user.")
    except Exception as exc:
        job = db.get(DownloadJob, job_id)
        if job:
            _update_job(
                db,
                job,
                status="failed",
                message="Processing failed",
                error=str(exc),
            )
    finally:
        _clear_cancel_flag(job_id)
        db.close()


def cleanup_expired_files() -> int:
    """Remove temporary files older than FILE_RETENTION_HOURS from Audio/ and Video/."""
    settings = get_settings()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.FILE_RETENTION_HOURS)
    removed = 0
    for item in settings.download_path.rglob("*"):
        if item.name == ".gitkeep" or not item.is_file():
            continue
        try:
            mtime = datetime.fromtimestamp(item.stat().st_mtime, tz=timezone.utc)
            if mtime < cutoff:
                item.unlink(missing_ok=True)
                removed += 1
        except OSError:
            pass
    return removed


def seed_initial_data(db: Session) -> None:
    """Seed default admin user, application settings, and demo history records."""
    settings = get_settings()

    # 1. Default Admin User (create or sync email/password from .env)
    admin_user = db.scalar(
        select(User).where(User.username == settings.DEFAULT_ADMIN_USERNAME)
    )
    if not admin_user:
        admin_user = User(
            username=settings.DEFAULT_ADMIN_USERNAME,
            email=settings.DEFAULT_ADMIN_EMAIL.lower(),
            full_name="System Administrator",
            password_hash=hash_password(settings.DEFAULT_ADMIN_PASSWORD),
            role="admin",
            is_active=True,
        )
        db.add(admin_user)
        db.flush()
        db.add(
            AdminUser(
                user_id=admin_user.id,
                access_level="superadmin",
                permissions_json=json.dumps(["*"]),
            )
        )
    else:
        # Keep admin credentials synced with .env if changed.
        from backend.utils.security import verify_password

        target_email = settings.DEFAULT_ADMIN_EMAIL.lower()
        if admin_user.email != target_email:
            admin_user.email = target_email
        if not verify_password(settings.DEFAULT_ADMIN_PASSWORD, admin_user.password_hash):
            admin_user.password_hash = hash_password(settings.DEFAULT_ADMIN_PASSWORD)
        admin_user.role = "admin"
        admin_user.is_active = True

    # 2. Default Application Settings
    defaults = [
        ("site_title", "MediaFlow Pro", "Application brand title", True),
        ("max_file_size_mb", str(settings.MAX_FILE_SIZE_MB), "Maximum output file size in MB", True),
        ("max_duration_seconds", str(settings.MAX_DURATION_SECONDS), "Maximum media duration in seconds", True),
        ("file_retention_hours", str(settings.FILE_RETENTION_HOURS), "Hours before temporary files auto-clean", True),
        ("default_video_quality", "720p", "Default MP4 resolution", True),
        ("default_audio_format", "mp3", "Default audio output format", True),
        ("default_audio_bitrate", "192k", "Default audio bitrate", True),
        ("allow_guest_downloads", "true", "Allow unauthenticated downloads for permitted sources", True),
    ]
    for key, value, desc, is_pub in defaults:
        existing = db.scalar(select(ApplicationSetting).where(ApplicationSetting.key == key))
        if not existing:
            db.add(
                ApplicationSetting(
                    key=key,
                    value=value,
                    description=desc,
                    is_public=is_pub,
                )
            )

    # 3. Sample History Rows (only when empty, so dashboard & history look populated)
    existing_history = db.scalar(select(DownloadHistory.id).limit(1))
    if not existing_history:
        now = datetime.now(timezone.utc)
        samples = [
            {
                "url": "sample://demo-video",
                "source_name": "Authorized Demo Sample",
                "title": "MediaFlow Pro Demo – Neon Studio Showcase",
                "creator": "MediaFlow Creative Studio",
                "media_type": "video",
                "output_format": "mp4",
                "quality": "1080p",
                "duration_seconds": 12,
                "file_size_bytes": 2_450_120,
                "file_name": "MediaFlow_Neon_Studio_Showcase.mp4",
                "status": "completed",
                "download_count": 3,
                "days_ago": 0,
            },
            {
                "url": "sample://demo-audio",
                "source_name": "Authorized Demo Sample",
                "title": "MediaFlow Pro Demo – Ambient Synth Chord",
                "creator": "MediaFlow Audio Lab",
                "media_type": "audio",
                "output_format": "mp3",
                "quality": "320k",
                "duration_seconds": 15,
                "file_size_bytes": 612_480,
                "file_name": "Ambient_Synth_Chord.mp3",
                "status": "completed",
                "download_count": 5,
                "days_ago": 1,
            },
            {
                "url": "sample://demo-podcast",
                "source_name": "Authorized Demo Sample",
                "title": "MediaFlow Pro Demo – Creator Tech Brief",
                "creator": "MediaFlow Podcast Network",
                "media_type": "audio",
                "output_format": "m4a",
                "quality": "256k",
                "duration_seconds": 20,
                "file_size_bytes": 648_200,
                "file_name": "Creator_Tech_Brief.m4a",
                "status": "completed",
                "download_count": 2,
                "days_ago": 2,
            },
            {
                "url": "sample://demo-audio",
                "source_name": "Authorized Demo Sample",
                "title": "Studio Reference Tone (WAV Lossless)",
                "creator": "MediaFlow Audio Lab",
                "media_type": "audio",
                "output_format": "wav",
                "quality": "320k",
                "duration_seconds": 15,
                "file_size_bytes": 2_646_044,
                "file_name": "Studio_Reference_Tone.wav",
                "status": "completed",
                "download_count": 1,
                "days_ago": 4,
            },
        ]
        for s in samples:
            thumb = _make_sample_thumbnail(s["title"], s["media_type"])
            db.add(
                DownloadHistory(
                    user_id=admin_user.id,
                    url=s["url"],
                    source_name=s["source_name"],
                    title=s["title"],
                    creator=s["creator"],
                    thumbnail_url=thumb,
                    media_type=s["media_type"],
                    output_format=s["output_format"],
                    quality=s["quality"],
                    duration_seconds=s["duration_seconds"],
                    file_size_bytes=s["file_size_bytes"],
                    file_name=s["file_name"],
                    status=s["status"],
                    download_count=s["download_count"],
                    created_at=now - timedelta(days=s["days_ago"]),
                )
            )

    db.commit()
