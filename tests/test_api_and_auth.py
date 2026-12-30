"""Integration tests for REST APIs, authentication, RBAC, history, QR, and error handling."""

import uuid
import time
from types import SimpleNamespace


def test_health_endpoint(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert "ffmpeg_available" in data


def test_media_info_sample(client):
    res = client.post("/api/media/info", json={"url": "sample://demo-video"})
    assert res.status_code == 200
    data = res.json()
    assert data["is_sample"] is True
    assert data["duration_seconds"] > 0
    assert len(data["formats"]) >= 4


def test_media_info_rejects_ssrf(client):
    res = client.post("/api/media/info", json={"url": "http://127.0.0.1:8000/secret"})
    assert res.status_code == 400


def test_download_requires_authorization_checkbox(client):
    res = client.post(
        "/api/download",
        json={
            "url": "sample://demo-audio",
            "media_type": "audio",
            "output_format": "mp3",
            "quality": "192k",
            "authorization_confirmed": False,
        },
    )
    assert res.status_code == 400


def test_hosted_youtube_download_fails_fast(client, monkeypatch):
    import backend.routes.media as media_routes
    from backend.utils.validators import ValidatedURL

    monkeypatch.setattr(
        media_routes,
        "validate_media_url",
        lambda url, resolve_dns=True: ValidatedURL(
            url=url,
            domain="youtube.com",
            source_name="YouTube",
        ),
    )
    monkeypatch.setattr(
        media_routes,
        "get_settings",
        lambda: SimpleNamespace(APP_ENV="production"),
    )

    response = client.post(
        "/api/download",
        json={
            "url": "https://www.youtube.com/watch?v=authorized-demo",
            "media_type": "video",
            "output_format": "mp4",
            "quality": "720p",
            "authorization_confirmed": True,
        },
    )
    assert response.status_code == 503
    assert "unavailable from this hosted deployment" in response.json()["detail"]


def test_sample_audio_and_video_files_are_saved_and_downloadable(client):
    """Completed sample jobs must persist a file and serve it as an attachment."""
    for media_type, output_format, quality in (
        ("audio", "mp3", "192k"),
        ("video", "mp4", "360p"),
    ):
        started = client.post(
            "/api/download",
            json={
                "url": f"sample://demo-{ 'audio' if media_type == 'audio' else 'video' }",
                "media_type": media_type,
                "output_format": output_format,
                "quality": quality,
                "authorization_confirmed": True,
            },
        )
        assert started.status_code == 202, started.text
        job_id = started.json()["id"]

        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            job = client.get(f"/api/download/{job_id}")
            assert job.status_code == 200, job.text
            if job.json()["status"] in {"completed", "failed", "cancelled"}:
                break
            time.sleep(0.1)

        data = job.json()
        assert data["status"] == "completed", data.get("error_message")
        assert data["file_size_bytes"] > 0
        assert data["download_url"] == f"/api/download/{job_id}/file"

        saved = client.get(data["download_url"])
        assert saved.status_code == 200, saved.text
        assert len(saved.content) == data["file_size_bytes"]
        assert "attachment" in saved.headers.get("content-disposition", "")


def test_auth_register_login_me_and_admin_rbac(client):
    uname = f"user_{uuid.uuid4().hex[:8]}"
    reg = client.post(
        "/api/auth/register",
        json={
            "username": uname,
            "email": f"{uname}@example.com",
            "password": "StrongPassword123!",
            "full_name": "Test User",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == uname

    # Non-admin must be denied access to admin overview
    denied = client.get("/api/admin/overview", headers=headers)
    assert denied.status_code == 403

    # Admin login succeeds and can access overview
    from backend.config import get_settings

    s = get_settings()
    admin_login = client.post(
        "/api/auth/login",
        json={
            "username_or_email": s.DEFAULT_ADMIN_USERNAME,
            "password": s.DEFAULT_ADMIN_PASSWORD,
        },
    )
    assert admin_login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
    overview = client.get("/api/admin/overview", headers=admin_headers)
    assert overview.status_code == 200
    assert overview.json()["stats"]["total_users"] >= 2


def test_history_stats_qr_and_contact(client):
    hist = client.get("/api/history")
    assert hist.status_code == 200
    assert isinstance(hist.json(), list)

    stats = client.get("/api/stats")
    assert stats.status_code == 200
    assert "total_downloads" in stats.json()

    qr = client.post("/api/qr", json={"text": "https://example.com/demo"})
    assert qr.status_code == 200
    assert qr.json()["data_url"].startswith("data:image/png;base64,")

    contact = client.post(
        "/api/contact",
        json={
            "name": "Jane Tester",
            "email": "jane@example.com",
            "subject": "Feature feedback",
            "message": "Love the dark glassmorphism UI and WebSocket progress bar!",
        },
    )
    assert contact.status_code == 201


def test_not_found_job_returns_404(client):
    res = client.get("/api/download/non-existent-job-id")
    assert res.status_code == 404


def test_google_auth_config_and_unconfigured_guard(client):
    cfg = client.get("/api/auth/config")
    assert cfg.status_code == 200
    data = cfg.json()
    assert "google_enabled" in data

    if not data["google_enabled"]:
        res = client.post("/api/auth/google", json={"credential": "dummy-token-value"})
        assert res.status_code == 503


def test_security_headers_present(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Cross-Origin-Opener-Policy") == "same-origin-allow-popups"
    assert "Content-Security-Policy" in res.headers
    assert "Referrer-Policy" in res.headers


def test_oversized_request_rejected_413(client):
    res = client.post(
        "/api/contact",
        headers={"Content-Length": str(5 * 1024 * 1024)},
        content=b"{}",
    )
    assert res.status_code == 413


def test_production_security_guard_rejects_weak_secret():
    import pytest
    from backend.config import Settings

    weak = Settings(APP_ENV="production", SECRET_KEY="dev-only-short")
    with pytest.raises(RuntimeError):
        weak.validate_production_security()
