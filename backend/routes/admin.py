"""Admin analytics, user management, application settings, and contact routes."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import get_db
from backend.models import ApplicationSetting, ContactMessage, DownloadJob, User
from backend.routes.history import get_stats
from backend.routes.media import _serialize_job
from backend.schemas.schemas import (
    AdminOverviewResponse,
    ContactRequest,
    JobResponse,
    MessageResponse,
    SettingItem,
    SettingsUpdateRequest,
    UserResponse,
)
from backend.services.job_manager import cleanup_expired_files
from backend.utils.security import require_admin


router = APIRouter(prefix="/api", tags=["Admin, Settings & Contact"])


@router.get("/settings", response_model=list[SettingItem])
def get_public_settings(db: Session = Depends(get_db)):
    """Return public application settings."""
    rows = db.scalars(
        select(ApplicationSetting).where(ApplicationSetting.is_public.is_(True))
    ).all()
    return [
        SettingItem(
            key=r.key,
            value=r.value,
            description=r.description,
            is_public=r.is_public,
        )
        for r in rows
    ]


@router.put("/settings", response_model=MessageResponse)
def update_settings(
    payload: SettingsUpdateRequest,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """Update application settings (Admin only)."""
    updated = []
    for key, value in payload.settings.items():
        row = db.scalar(select(ApplicationSetting).where(ApplicationSetting.key == key))
        if row:
            row.value = str(value)
        else:
            db.add(ApplicationSetting(key=key, value=str(value), description="", is_public=True))
        updated.append(key)
    db.commit()
    return MessageResponse(message="Settings updated successfully.", detail={"keys": updated})


@router.post("/contact", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
def submit_contact_message(payload: ContactRequest, db: Session = Depends(get_db)):
    """Store a contact inquiry in the database."""
    msg = ContactMessage(
        name=payload.name.strip(),
        email=payload.email.lower(),
        subject=payload.subject.strip(),
        message=payload.message.strip(),
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return MessageResponse(
        message="Thank you! Your message has been received.",
        detail={"id": msg.id},
    )


@router.get("/admin/overview", response_model=AdminOverviewResponse)
def admin_overview(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """Return comprehensive admin system overview (Admin only)."""
    settings = get_settings()
    stats = get_stats(db=db)

    files = [
        p for p in settings.download_path.rglob("*") if p.is_file() and p.name != ".gitkeep"
    ]
    disk_usage = sum(p.stat().st_size for p in files)

    return AdminOverviewResponse(
        stats=stats,
        disk_files_count=len(files),
        disk_usage_bytes=disk_usage,
        allowed_domains=settings.allowed_domain_list,
        max_file_size_mb=settings.MAX_FILE_SIZE_MB,
        max_duration_seconds=settings.MAX_DURATION_SECONDS,
        queue_mode="celery+redis" if settings.USE_CELERY else "async-threadpool",
    )


@router.get("/admin/users", response_model=list[UserResponse])
def admin_list_users(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """List all registered users (Admin only)."""
    users = db.scalars(select(User).order_by(desc(User.created_at))).all()
    return [UserResponse.model_validate(u) for u in users]


@router.delete("/admin/users/{user_id}", response_model=MessageResponse)
def admin_delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Delete a user account (Admin only, cannot self-delete)."""
    if user_id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot delete their own active account.",
        )
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    db.delete(user)
    db.commit()
    return MessageResponse(message="User deleted.", detail={"id": user_id})


@router.get("/admin/jobs", response_model=list[JobResponse])
def admin_list_jobs(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """List all recent download jobs for admin monitoring."""
    jobs = db.scalars(select(DownloadJob).order_by(desc(DownloadJob.created_at)).limit(100)).all()
    return [_serialize_job(j) for j in jobs]


@router.post("/admin/cleanup", response_model=MessageResponse)
def admin_trigger_cleanup(_admin: User = Depends(require_admin)):
    """Run manual cleanup of expired temporary media files."""
    removed = cleanup_expired_files()
    return MessageResponse(
        message=f"Cleanup complete. Removed {removed} expired file(s).",
        detail={"removed_files": removed},
    )
