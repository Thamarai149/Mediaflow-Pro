"""Application configuration loaded from environment variables / .env."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Centralized, validated application settings."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "MediaFlow Pro"
    APP_ENV: str = "development"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True
    HOST: str = "127.0.0.1"
    PORT: int = 8000

    # Database
    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'mediaflow.db').as_posix()}"

    # JWT Security
    SECRET_KEY: str = "dev-only-change-this-to-a-long-random-hex-secret-key-64-chars"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120

    # Google Sign-In (OAuth 2.0 Web Client ID from Google Cloud Console)
    GOOGLE_CLIENT_ID: str = ""

    # Default Admin Seed
    DEFAULT_ADMIN_USERNAME: str = "admin"
    DEFAULT_ADMIN_EMAIL: str = "admin@mediaflow.local"
    DEFAULT_ADMIN_PASSWORD: str = "Admin@12345"

    # Storage & Processing Limits
    DOWNLOAD_DIR: str = r"C:\Users\THAMARAISELVAN\Downloads\MediaFlow Pro"
    MAX_FILE_SIZE_MB: int = 5000
    MAX_DURATION_SECONDS: int = 7200
    FILE_RETENTION_HOURS: int = 24
    MAX_BATCH_URLS: int = 10

    # Approved Source Domains (comma-separated)
    ALLOWED_DOMAINS: str = (
        "youtube.com,www.youtube.com,m.youtube.com,youtu.be,"
        "vimeo.com,www.vimeo.com,"
        "soundcloud.com,www.soundcloud.com,"
        "archive.org,www.archive.org,"
        "upload.wikimedia.org,commons.wikimedia.org,"
        "samplelib.com,filesamples.com"
    )

    # Rate Limiting & Proxy Security
    RATE_LIMIT_REQUESTS: int = 60
    AUTH_RATE_LIMIT_REQUESTS: int = 15
    RATE_LIMIT_WINDOW_SECONDS: int = 60
    TRUST_PROXY_HEADERS: bool = True
    ALLOWED_HOSTS: str = "*"
    MAX_REQUEST_BODY_BYTES: int = 2_097_152  # 2 MB

    # Optional Redis / Celery
    USE_CELERY: bool = False
    REDIS_URL: str = "redis://localhost:6379/0"

    # CORS
    CORS_ORIGINS: str = (
        "http://127.0.0.1:8000,http://localhost:8000,"
        "http://127.0.0.1:5500,http://localhost:5500"
    )

    # Built-in FFmpeg synthetic sample generator for authorized demo/testing
    ENABLE_SAMPLE_MEDIA: bool = True

    @property
    def download_path(self) -> Path:
        p = Path(self.DOWNLOAD_DIR)
        if not p.is_absolute():
            p = (BASE_DIR / p).resolve()
        p.mkdir(parents=True, exist_ok=True)
        (p / "Audio").mkdir(parents=True, exist_ok=True)
        (p / "Video").mkdir(parents=True, exist_ok=True)
        return p

    def media_download_dir(self, media_type: str) -> Path:
        """Return the Audio or Video subfolder inside download_path."""
        subfolder = "Audio" if media_type.strip().lower() == "audio" else "Video"
        target = self.download_path / subfolder
        target.mkdir(parents=True, exist_ok=True)
        return target

    @property
    def allowed_domain_list(self) -> List[str]:
        return [
            d.strip().lower().lstrip(".")
            for d in self.ALLOWED_DOMAINS.split(",")
            if d.strip()
        ]

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def allowed_host_list(self) -> List[str]:
        return [h.strip() for h in self.ALLOWED_HOSTS.split(",") if h.strip()]

    @property
    def max_file_size_bytes(self) -> int:
        return self.MAX_FILE_SIZE_MB * 1024 * 1024

    def validate_production_security(self) -> None:
        """Fail fast if production mode is started with insecure default secrets."""
        if self.APP_ENV.lower() != "production":
            return
        if self.SECRET_KEY.startswith("dev-only-") or len(self.SECRET_KEY) < 32:
            raise RuntimeError(
                "SECURITY ERROR: Set a strong SECRET_KEY (>= 32 chars) before running in production!"
            )
        if self.DEFAULT_ADMIN_PASSWORD in {"Admin@12345", "admin", "password", "123456"}:
            raise RuntimeError(
                "SECURITY ERROR: Change DEFAULT_ADMIN_PASSWORD from the weak default in production!"
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
