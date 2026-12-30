"""Pydantic v2 schemas for MediaFlow Pro APIs."""

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# ---------- Common ----------

class HealthResponse(BaseModel):
    status: str
    app_name: str
    version: str
    environment: str
    database: str
    ffmpeg_available: bool
    ffmpeg_version: str
    ytdlp_available: bool
    queue_mode: str
    timestamp: datetime


class MessageResponse(BaseModel):
    message: str
    detail: Optional[dict[str, Any]] = None


# ---------- Auth ----------

class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=40, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=120)


class LoginRequest(BaseModel):
    username_or_email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class GoogleAuthRequest(BaseModel):
    credential: str = Field(..., min_length=10, description="Google Identity Services ID token (JWT).")


class AuthConfigResponse(BaseModel):
    google_enabled: bool
    google_client_id: str = ""


class UserProfileUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=120)
    preferred_theme: Optional[Literal["dark", "light"]] = None
    default_audio_format: Optional[Literal["mp3", "m4a", "wav"]] = None
    default_audio_bitrate: Optional[
        Literal["64k", "96k", "128k", "192k", "256k", "320k"]
    ] = None
    default_video_quality: Optional[
        Literal["144p", "240p", "360p", "480p", "720p", "1080p", "1440p", "2160p"]
    ] = None


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    full_name: str
    role: str
    is_active: bool
    preferred_theme: str
    default_audio_format: str
    default_audio_bitrate: str
    default_video_quality: str
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserResponse


# ---------- Media ----------

class MediaFormatOption(BaseModel):
    format_id: str
    media_type: Literal["audio", "video"]
    ext: str
    quality: str
    filesize_bytes: Optional[int] = None
    note: str = ""


class MediaInfoRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=2048)


class MediaInfoResponse(BaseModel):
    url: str
    source_domain: str
    source_name: str
    title: str
    creator: str
    duration_seconds: int
    duration_formatted: str
    thumbnail_url: str
    description: str
    is_sample: bool = False
    formats: list[MediaFormatOption]


# ---------- Downloads & Jobs ----------

class DownloadRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=2048)
    media_type: Literal["audio", "video"] = "video"
    output_format: Literal["mp4", "mp3", "m4a", "wav"] = "mp4"
    quality: str = Field(default="720p", max_length=24)
    authorization_confirmed: bool = Field(
        default=False,
        description="User confirms ownership or explicit permission to download/convert.",
    )


class BatchDownloadRequest(BaseModel):
    urls: list[str] = Field(..., min_length=1, max_length=10)
    media_type: Literal["audio", "video"] = "video"
    output_format: Literal["mp4", "mp3", "m4a", "wav"] = "mp4"
    quality: str = Field(default="720p", max_length=24)
    authorization_confirmed: bool = Field(default=False)


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    url: str
    source_domain: str
    media_type: str
    output_format: str
    quality: str
    title: str
    creator: str
    thumbnail_url: str
    duration_seconds: int
    status: str
    progress: float
    status_message: str
    error_message: str
    file_name: str
    file_size_bytes: int
    download_url: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None


class BatchDownloadResponse(BaseModel):
    created_count: int
    rejected_count: int
    jobs: list[JobResponse]
    errors: list[dict[str, str]]


# ---------- History & Stats ----------

class HistoryItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: Optional[str]
    url: str
    source_name: str
    title: str
    creator: str
    thumbnail_url: str
    media_type: str
    output_format: str
    quality: str
    duration_seconds: int
    file_size_bytes: int
    file_name: str
    status: str
    download_count: int
    created_at: datetime


class StatsResponse(BaseModel):
    total_downloads: int
    completed_jobs: int
    active_jobs: int
    failed_jobs: int
    audio_count: int
    video_count: int
    total_storage_bytes: int
    total_users: int
    recent_daily: list[dict[str, Any]]
    format_breakdown: list[dict[str, Any]]


# ---------- Settings, QR, Contact ----------

class SettingItem(BaseModel):
    key: str
    value: str
    description: str = ""
    is_public: bool = True


class SettingsUpdateRequest(BaseModel):
    settings: dict[str, str]


class QRRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2048)


class QRResponse(BaseModel):
    text: str
    data_url: str


class ContactRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    subject: str = Field(..., min_length=3, max_length=200)
    message: str = Field(..., min_length=10, max_length=4000)


class AdminOverviewResponse(BaseModel):
    stats: StatsResponse
    disk_files_count: int
    disk_usage_bytes: int
    allowed_domains: list[str]
    max_file_size_mb: int
    max_duration_seconds: int
    queue_mode: str
