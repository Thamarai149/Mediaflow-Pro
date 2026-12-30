"""ORM models package. Importing this registers all tables on Base.metadata."""

from backend.models.entities import (
    AdminUser,
    ApplicationSetting,
    ContactMessage,
    DownloadHistory,
    DownloadJob,
    MediaMetadata,
    User,
)

__all__ = [
    "User",
    "AdminUser",
    "MediaMetadata",
    "DownloadJob",
    "DownloadHistory",
    "ApplicationSetting",
    "ContactMessage",
]
