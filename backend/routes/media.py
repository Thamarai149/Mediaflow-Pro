"""Media inspection, download job management, batch processing, and QR routes."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import get_db
from backend.models import DownloadHistory, DownloadJob, MediaMetadata, User
from backend.schemas.schemas import (
    BatchDownloadRequest,
    BatchDownloadResponse,
    DownloadRequest,
    JobResponse,
    MediaFormatOption,
    MediaInfoRequest,
    MediaInfoResponse,
    MessageResponse,
    QRRequest,
    QRResponse,
)
from backend.services.job_manager import create_and_submit_job, request_job_cancel
from backend.services.media_service import fetch_media_info
from backend.utils.helpers import format_duration, generate_qr_data_url, hash_url
from backend.utils.security import get_optional_user
from backend.utils.validators import (
    ValidationError,
    ensure_safe_path,
    validate_format_and_quality,
    validate_media_url,
)


router = APIRouter(prefix="/api", tags=["Media & Downloads"])


def _hosted_youtube_download_error() -> str:
    return (
        "YouTube downloads are unavailable from this hosted deployment because YouTube "
        "blocks automated requests from its server IP. Run the backend locally on your PC "
        "to use your own network connection, or choose an authorized source supported by "
        "this deployment."
    )


def _serialize_job(job: DownloadJob) -> JobResponse:
    return JobResponse(
        id=job.id,
        url=job.url,
        source_domain=job.source_domain,
        media_type=job.media_type,
        output_format=job.output_format,
        quality=job.quality,
        title=job.title,
        creator=job.creator,
        thumbnail_url=job.thumbnail_url,
        duration_seconds=job.duration_seconds,
        status=job.status,
        progress=round(job.progress, 1),
        status_message=job.status_message,
        error_message=job.error_message,
        file_name=job.file_name,
        file_size_bytes=job.file_size_bytes,
        download_url=f"/api/download/{job.id}/file" if job.status == "completed" else None,
        created_at=job.created_at,
        updated_at=job.updated_at,
        completed_at=job.completed_at,
    )


@router.post("/media/info", response_model=MediaInfoResponse)
def get_media_info(payload: MediaInfoRequest, db: Session = Depends(get_db)):
    """Validate a submitted URL and fetch permitted media metadata."""
    try:
        validated = validate_media_url(payload.url, resolve_dns=True)
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    url_digest = hash_url(validated.url)
    existing = db.scalar(select(MediaMetadata).where(MediaMetadata.url_hash == url_digest))

    # Return fresh complete metadata from cache (skip re-fetching within 30 minutes).
    if existing and existing.duration_seconds > 0 and existing.updated_at:
        updated = existing.updated_at
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - updated < timedelta(minutes=30):
            try:
                cached_formats = [
                    MediaFormatOption(**item) for item in json.loads(existing.formats_json or "[]")
                ]
            except Exception:
                cached_formats = []
            if cached_formats:
                return MediaInfoResponse(
                    url=validated.url,
                    source_domain=existing.source_domain,
                    source_name=existing.source_name,
                    title=existing.title,
                    creator=existing.creator,
                    duration_seconds=existing.duration_seconds,
                    duration_formatted=format_duration(existing.duration_seconds),
                    thumbnail_url=existing.thumbnail_url,
                    description=existing.description,
                    is_sample=validated.is_sample,
                    formats=cached_formats,
                )

    try:
        info = fetch_media_info(validated)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Unable to retrieve media information: {exc}",
        ) from exc

    # Cache metadata in database.
    formats_dump = json.dumps([f.model_dump() for f in info.formats])
    if existing:
        existing.title = info.title
        existing.creator = info.creator
        existing.duration_seconds = info.duration_seconds
        existing.thumbnail_url = info.thumbnail_url
        existing.description = info.description
        existing.formats_json = formats_dump
    else:
        db.add(
            MediaMetadata(
                url=validated.url,
                url_hash=url_digest,
                source_domain=validated.domain,
                source_name=validated.source_name,
                title=info.title,
                creator=info.creator,
                duration_seconds=info.duration_seconds,
                thumbnail_url=info.thumbnail_url,
                description=info.description,
                formats_json=formats_dump,
            )
        )
    db.commit()
    return info


@router.post("/download", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
def start_download(
    payload: DownloadRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
):
    """Queue an authorized media download/conversion job."""
    if not payload.authorization_confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please confirm that you own this media or have explicit permission to download/convert it.",
        )

    try:
        validated = validate_media_url(payload.url, resolve_dns=True)
        mtype, fmt, qual = validate_format_and_quality(
            payload.media_type, payload.output_format, payload.quality
        )
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if get_settings().APP_ENV.lower() == "production" and validated.source_name == "YouTube":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_hosted_youtube_download_error(),
        )

    client_ip = request.client.host if request.client else "unknown"
    job = create_and_submit_job(
        db=db,
        validated=validated,
        media_type=mtype,
        output_format=fmt,
        quality=qual,
        user_id=current_user.id if current_user else None,
        client_ip=client_ip,
        authorization_confirmed=True,
    )
    return _serialize_job(job)


@router.post("/download/batch", response_model=BatchDownloadResponse, status_code=status.HTTP_202_ACCEPTED)
def start_batch_download(
    payload: BatchDownloadRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
):
    """Queue multiple authorized media URLs in a batch."""
    if not payload.authorization_confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please confirm authorization for all submitted URLs.",
        )

    settings = get_settings()
    if len(payload.urls) > settings.MAX_BATCH_URLS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum {settings.MAX_BATCH_URLS} URLs allowed per batch.",
        )

    try:
        mtype, fmt, qual = validate_format_and_quality(
            payload.media_type, payload.output_format, payload.quality
        )
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    client_ip = request.client.host if request.client else "unknown"
    created: list[JobResponse] = []
    errors: list[dict[str, str]] = []

    for raw_url in payload.urls:
        url = raw_url.strip()
        if not url:
            continue
        try:
            validated = validate_media_url(url, resolve_dns=True)
            if get_settings().APP_ENV.lower() == "production" and validated.source_name == "YouTube":
                errors.append({"url": url, "error": _hosted_youtube_download_error()})
                continue
            job = create_and_submit_job(
                db=db,
                validated=validated,
                media_type=mtype,
                output_format=fmt,
                quality=qual,
                user_id=current_user.id if current_user else None,
                client_ip=client_ip,
                authorization_confirmed=True,
            )
            created.append(_serialize_job(job))
        except ValidationError as exc:
            errors.append({"url": url, "error": str(exc)})

    return BatchDownloadResponse(
        created_count=len(created),
        rejected_count=len(errors),
        jobs=created,
        errors=errors,
    )


@router.get("/jobs", response_model=list[JobResponse])
def list_recent_jobs(
    limit: int = Query(default=25, ge=1, le=100),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
):
    """List recent download jobs for live queue monitoring."""
    stmt = select(DownloadJob).order_by(desc(DownloadJob.created_at)).limit(limit)
    if status_filter:
        stmt = (
            select(DownloadJob)
            .where(DownloadJob.status == status_filter)
            .order_by(desc(DownloadJob.created_at))
            .limit(limit)
        )
    jobs = db.scalars(stmt).all()
    return [_serialize_job(j) for j in jobs]


@router.get("/download/{job_id}", response_model=JobResponse)
def get_job_status(job_id: str, db: Session = Depends(get_db)):
    """Get current status and progress for a download job."""
    job = db.get(DownloadJob, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Download job not found.")
    return _serialize_job(job)


@router.get("/download/{job_id}/file")
def download_job_file(job_id: str, db: Session = Depends(get_db)):
    """Stream the completed media file safely with path traversal protection."""
    settings = get_settings()
    job = db.get(DownloadJob, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Download job not found.")
    if job.status != "completed" or not job.file_path:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"File is not ready yet (current status: {job.status}).",
        )

    try:
        safe_path = ensure_safe_path(settings.download_path, Path(job.file_path))
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    if not safe_path.exists() or not safe_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File has expired or been removed by automatic cleanup.",
        )

    # Increment download counter on history entry if present.
    hist = db.scalar(select(DownloadHistory).where(DownloadHistory.job_id == job.id))
    if hist:
        hist.download_count += 1
        db.commit()

    media_types = {
        "mp4": "video/mp4",
        "mp3": "audio/mpeg",
        "m4a": "audio/mp4",
        "wav": "audio/wav",
    }
    content_type = media_types.get(job.output_format.lower(), "application/octet-stream")
    return FileResponse(
        path=safe_path,
        media_type=content_type,
        filename=job.file_name or safe_path.name,
    )


@router.post("/download/{job_id}/cancel", response_model=MessageResponse)
def cancel_download_job(job_id: str, db: Session = Depends(get_db)):
    """Request cancellation of a queued or active download job."""
    job = db.get(DownloadJob, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Download job not found.")

    if job.status in {"completed", "failed", "cancelled"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot cancel job in '{job.status}' state.",
        )

    job.cancel_requested = True
    job.status = "cancelled"
    job.status_message = "Cancellation requested by user."
    db.commit()
    request_job_cancel(job_id)

    return MessageResponse(message="Download job cancellation requested.", detail={"job_id": job_id})


@router.post("/qr", response_model=QRResponse)
def create_qr_code(payload: QRRequest):
    """Generate a base64 PNG QR code for sharing media links or download URLs."""
    data_url = generate_qr_data_url(payload.text.strip())
    return QRResponse(text=payload.text.strip(), data_url=data_url)
