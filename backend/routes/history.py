"""Download history and analytics statistics routes."""

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import DownloadHistory, DownloadJob, User
from backend.schemas.schemas import HistoryItemResponse, MessageResponse, StatsResponse


router = APIRouter(prefix="/api", tags=["History & Stats"])


@router.get("/history", response_model=list[HistoryItemResponse])
def get_history(
    search: Optional[str] = Query(default=None, max_length=120),
    media_type: Optional[str] = Query(default=None),
    output_format: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Retrieve download history with optional search and filters."""
    stmt = select(DownloadHistory).order_by(desc(DownloadHistory.created_at))

    if media_type in {"audio", "video"}:
        stmt = stmt.where(DownloadHistory.media_type == media_type)
    if output_format in {"mp4", "mp3", "m4a", "wav"}:
        stmt = stmt.where(DownloadHistory.output_format == output_format)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                DownloadHistory.title.ilike(pattern),
                DownloadHistory.creator.ilike(pattern),
                DownloadHistory.source_name.ilike(pattern),
            )
        )

    rows = db.scalars(stmt.limit(limit)).all()
    return [HistoryItemResponse.model_validate(r) for r in rows]


@router.delete("/history/{history_id}", response_model=MessageResponse)
def delete_history_item(history_id: int, db: Session = Depends(get_db)):
    """Delete a download history entry by ID."""
    entry = db.get(DownloadHistory, history_id)
    if not entry:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="History record not found.",
        )
    db.delete(entry)
    db.commit()
    return MessageResponse(message="History record deleted.", detail={"id": history_id})


@router.get("/stats", response_model=StatsResponse)
def get_stats(db: Session = Depends(get_db)):
    """Return aggregated download statistics for Dashboard and Home pages."""
    total_downloads = db.scalar(select(func.count(DownloadHistory.id))) or 0
    completed_jobs = (
        db.scalar(select(func.count(DownloadJob.id)).where(DownloadJob.status == "completed")) or 0
    )
    active_jobs = (
        db.scalar(
            select(func.count(DownloadJob.id)).where(
                DownloadJob.status.in_(["queued", "processing", "downloading"])
            )
        )
        or 0
    )
    failed_jobs = (
        db.scalar(select(func.count(DownloadJob.id)).where(DownloadJob.status == "failed")) or 0
    )
    audio_count = (
        db.scalar(select(func.count(DownloadHistory.id)).where(DownloadHistory.media_type == "audio"))
        or 0
    )
    video_count = (
        db.scalar(select(func.count(DownloadHistory.id)).where(DownloadHistory.media_type == "video"))
        or 0
    )
    total_storage_bytes = db.scalar(select(func.coalesce(func.sum(DownloadHistory.file_size_bytes), 0))) or 0
    total_users = db.scalar(select(func.count(User.id))) or 0

    # Format breakdown
    fmt_rows = db.execute(
        select(DownloadHistory.output_format, func.count(DownloadHistory.id)).group_by(
            DownloadHistory.output_format
        )
    ).all()
    format_breakdown = [{"format": r[0].upper(), "count": int(r[1])} for r in fmt_rows]

    # Last 7 days chart
    today = datetime.now(timezone.utc).date()
    history_dates = db.scalars(
        select(DownloadHistory.created_at).where(
            DownloadHistory.created_at >= datetime.now(timezone.utc) - timedelta(days=7)
        )
    ).all()
    counts_by_day: dict[str, int] = {}
    for dt in history_dates:
        key = dt.date().isoformat()
        counts_by_day[key] = counts_by_day.get(key, 0) + 1

    recent_daily = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        key = day.isoformat()
        recent_daily.append(
            {
                "date": key,
                "label": day.strftime("%a"),
                "count": counts_by_day.get(key, 0),
            }
        )

    return StatsResponse(
        total_downloads=int(total_downloads),
        completed_jobs=int(completed_jobs),
        active_jobs=int(active_jobs),
        failed_jobs=int(failed_jobs),
        audio_count=int(audio_count),
        video_count=int(video_count),
        total_storage_bytes=int(total_storage_bytes),
        total_users=int(total_users),
        recent_daily=recent_daily,
        format_breakdown=format_breakdown,
    )
