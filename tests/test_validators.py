"""Unit tests for URL validation, SSRF protection, format allowlists, and path safety."""

from pathlib import Path

import pytest

from backend.utils.validators import (
    ValidationError,
    ensure_safe_path,
    sanitize_filename,
    validate_format_and_quality,
    validate_media_url,
)


def test_accepts_sample_urls():
    v = validate_media_url("sample://demo-video", resolve_dns=False)
    assert v.is_sample is True
    assert v.sample_id == "demo-video"


def test_accepts_approved_youtube_domain():
    v = validate_media_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ", resolve_dns=False)
    assert v.source_name == "YouTube"
    assert v.is_sample is False


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "ftp://youtube.com/video.mp4",
        "javascript:alert(1)",
        "http://127.0.0.1:8000/api/health",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://192.168.1.1/secret",
        "https://user:pass@www.youtube.com/watch?v=abc",
        "https://evil-unapproved-site.example/video",
        "sample://does-not-exist",
    ],
)
def test_blocks_unsafe_or_disallowed_urls(bad_url):
    with pytest.raises(ValidationError):
        validate_media_url(bad_url, resolve_dns=False)


def test_format_and_quality_validation():
    assert validate_format_and_quality("audio", "mp3", "320k") == ("audio", "mp3", "320k")
    assert validate_format_and_quality("audio", "wav", "invalid") == ("audio", "wav", "192k")
    assert validate_format_and_quality("video", "mp4", "1080p") == ("video", "mp4", "1080p")
    assert validate_format_and_quality("video", "mp4", "2k") == ("video", "mp4", "1440p")
    assert validate_format_and_quality("video", "mp4", "4k") == ("video", "mp4", "2160p")
    with pytest.raises(ValidationError):
        validate_format_and_quality("audio", "exe", "192k")
    with pytest.raises(ValidationError):
        validate_format_and_quality("video", "mkv", "720p")


def test_sanitize_filename_removes_traversal_and_specials():
    assert sanitize_filename("../../etc/passwd") == "etc_passwd"
    assert ":" not in sanitize_filename("Title: Part 1 / 2 *?")


def test_ensure_safe_path_blocks_traversal(tmp_path: Path):
    base = tmp_path / "downloads"
    base.mkdir()
    safe = ensure_safe_path(base, base / "file.mp4")
    assert safe.parent == base.resolve()

    with pytest.raises(ValidationError):
        ensure_safe_path(base, base / ".." / "secret.txt")
