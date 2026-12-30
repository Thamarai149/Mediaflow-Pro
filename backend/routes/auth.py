"""JWT authentication, Google Sign-In, and user profile routes."""

import re
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import get_db
from backend.models import AdminUser, User
from backend.schemas.schemas import (
    AuthConfigResponse,
    GoogleAuthRequest,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserProfileUpdate,
    UserResponse,
)
from backend.utils.security import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)


router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _make_unique_username(db: Session, email: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9_.-]+", "_", email.split("@")[0].lower()).strip("._-") or "user"
    base = base[:30]
    candidate = base
    suffix = 1
    while db.scalar(select(User.id).where(User.username == candidate)):
        candidate = f"{base}_{suffix}"
        suffix += 1
    return candidate


@router.get("/config", response_model=AuthConfigResponse)
def get_auth_config():
    """Expose public authentication configuration (e.g. Google Client ID)."""
    settings = get_settings()
    cid = settings.GOOGLE_CLIENT_ID.strip()
    return AuthConfigResponse(google_enabled=bool(cid), google_client_id=cid)


@router.post("/google", response_model=TokenResponse)
def google_sign_in(payload: GoogleAuthRequest, db: Session = Depends(get_db)):
    """Verify a Google ID token and issue a MediaFlow Pro JWT session token."""
    settings = get_settings()
    client_id = settings.GOOGLE_CLIENT_ID.strip()
    if not client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google Sign-In is not configured yet. Add GOOGLE_CLIENT_ID to your .env file.",
        )

    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token

        id_info = id_token.verify_oauth2_token(
            payload.credential,
            google_requests.Request(),
            client_id,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid Google sign-in token: {exc}",
        ) from exc

    if not id_info.get("email_verified"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your Google account email must be verified to sign in.",
        )

    email = str(id_info.get("email", "")).strip().lower()
    full_name = str(id_info.get("name", "")).strip() or email.split("@")[0]
    if not email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google token did not include an email address.",
        )

    user = db.scalar(select(User).where(User.email == email))
    if not user:
        username = _make_unique_username(db, email)
        user = User(
            username=username,
            email=email,
            full_name=full_name[:120],
            password_hash=hash_password(secrets.token_urlsafe(32)),
            role="user",
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    elif not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated.",
        )

    token = create_access_token(subject=user.id, role=user.role)
    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=UserResponse.model_validate(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register_user(payload: RegisterRequest, db: Session = Depends(get_db)):
    """Register a new standard user and issue a JWT token."""
    settings = get_settings()
    existing = db.scalar(
        select(User).where(
            or_(User.username == payload.username.lower(), User.email == payload.email.lower())
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username or email is already registered.",
        )

    user = User(
        username=payload.username.lower(),
        email=payload.email.lower(),
        full_name=payload.full_name.strip() or payload.username,
        password_hash=hash_password(payload.password),
        role="user",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(subject=user.id, role=user.role)
    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=UserResponse.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
def login_user(payload: LoginRequest, db: Session = Depends(get_db)):
    """Authenticate a user by username or email and return a JWT token."""
    settings = get_settings()
    ident = payload.username_or_email.strip().lower()
    user = db.scalar(select(User).where(or_(User.username == ident, User.email == ident)))

    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated.",
        )

    if user.role == "admin":
        admin_rec = db.scalar(select(AdminUser).where(AdminUser.user_id == user.id))
        if admin_rec:
            admin_rec.last_login_at = datetime.now(timezone.utc)
            db.commit()

    token = create_access_token(subject=user.id, role=user.role)
    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=UserResponse.model_validate(user),
    )


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    """Return the authenticated user's profile."""
    return UserResponse.model_validate(current_user)


@router.put("/profile", response_model=UserResponse)
def update_profile(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update profile preferences for the authenticated user."""
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.preferred_theme is not None:
        current_user.preferred_theme = payload.preferred_theme
    if payload.default_audio_format is not None:
        current_user.default_audio_format = payload.default_audio_format
    if payload.default_audio_bitrate is not None:
        current_user.default_audio_bitrate = payload.default_audio_bitrate
    if payload.default_video_quality is not None:
        current_user.default_video_quality = payload.default_video_quality

    db.commit()
    db.refresh(current_user)
    return UserResponse.model_validate(current_user)
