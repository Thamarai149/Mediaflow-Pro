"""Strict URL validation, SSRF protection, format allowlists, and path safety."""

import ipaddress
import re
import socket
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from backend.config import get_settings


AUDIO_FORMATS = {"mp3", "m4a", "wav"}
VIDEO_FORMATS = {"mp4"}
ALL_FORMATS = AUDIO_FORMATS | VIDEO_FORMATS

ALLOWED_AUDIO_BITRATES = {"64k", "96k", "128k", "192k", "256k", "320k"}
ALLOWED_VIDEO_QUALITIES = {
    "144p",
    "240p",
    "360p",
    "480p",
    "720p",
    "1080p",
    "1440p",
    "2160p",
}
VIDEO_QUALITY_ALIASES = {"2k": "1440p", "4k": "2160p"}

BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "0.0.0.0",
}

SOURCE_DISPLAY_NAMES = {
    "youtube.com": "YouTube",
    "youtu.be": "YouTube",
    "vimeo.com": "Vimeo",
    "soundcloud.com": "SoundCloud",
    "archive.org": "Internet Archive",
    "upload.wikimedia.org": "Wikimedia Commons",
    "commons.wikimedia.org": "Wikimedia Commons",
    "samplelib.com": "SampleLib",
    "filesamples.com": "FileSamples",
}

SAMPLE_MEDIA_CATALOG = {
    "demo-video": {
        "title": "MediaFlow Pro Demo – Neon Studio Showcase (Authorized Sample)",
        "creator": "MediaFlow Creative Studio",
        "duration_seconds": 12,
        "description": "Built-in authorized royalty-free synthetic video generated locally with FFmpeg for testing downloads, quality selection, and live WebSocket progress.",
        "kind": "video",
    },
    "demo-audio": {
        "title": "MediaFlow Pro Demo – Ambient Synth Chord (Authorized Sample)",
        "creator": "MediaFlow Audio Lab",
        "duration_seconds": 15,
        "description": "Built-in authorized royalty-free synthetic audio generated locally with FFmpeg for testing MP3, M4A, and WAV bitrate conversions.",
        "kind": "audio",
    },
    "demo-podcast": {
        "title": "MediaFlow Pro Demo – Creator Tech Brief (Authorized Sample)",
        "creator": "MediaFlow Podcast Network",
        "duration_seconds": 20,
        "description": "Authorized local sample clip for testing batch queues, download history, and QR code sharing.",
        "kind": "audio",
    },
}


class ValidationError(ValueError):
    """Raised when a URL, format, quality, or path fails security checks."""


@dataclass(frozen=True)
class ValidatedURL:
    url: str
    domain: str
    source_name: str
    is_sample: bool = False
    sample_id: str = ""


def _is_ip_disallowed(ip_str: str) -> bool:
    """Return True if IP address is private, loopback, link-local, multicast, or reserved."""
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _match_source_name(hostname: str) -> str:
    host = hostname.lower().lstrip(".")
    for suffix, name in SOURCE_DISPLAY_NAMES.items():
        if host == suffix or host.endswith("." + suffix):
            return name
    return host


def _is_domain_allowed(hostname: str, allowed_domains: list[str]) -> bool:
    host = hostname.lower().lstrip(".")
    for allowed in allowed_domains:
        if host == allowed or host.endswith("." + allowed):
            return True
    return False


def validate_media_url(raw_url: str, resolve_dns: bool = True) -> ValidatedURL:
    """Validate URL syntax, scheme, SSRF safety, and approved source domain."""
    settings = get_settings()
    url = (raw_url or "").strip()

    if not url:
        raise ValidationError("URL cannot be empty.")
    if len(url) > 2048:
        raise ValidationError("URL exceeds maximum allowed length (2048 characters).")
    if any(ch in url for ch in ("\r", "\n", "\t", "\x00")):
        raise ValidationError("URL contains invalid control characters.")

    # Handle authorized built-in FFmpeg demo samples: sample://demo-video
    if url.lower().startswith("sample://"):
        if not settings.ENABLE_SAMPLE_MEDIA:
            raise ValidationError("Sample media mode is disabled on this server.")
        sample_id = url[len("sample://") :].strip().lower()
        if sample_id not in SAMPLE_MEDIA_CATALOG:
            valid_ids = ", ".join(sorted(SAMPLE_MEDIA_CATALOG.keys()))
            raise ValidationError(f"Unknown sample ID. Try one of: {valid_ids}.")
        return ValidatedURL(
            url=f"sample://{sample_id}",
            domain="sample.mediaflow.local",
            source_name="Authorized Demo Sample",
            is_sample=True,
            sample_id=sample_id,
        )

    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValidationError("Only http:// and https:// URLs are permitted.")
    if parsed.username or parsed.password:
        raise ValidationError("URLs containing embedded credentials are not permitted.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise ValidationError("URL must include a valid hostname.")

    if hostname in BLOCKED_HOSTNAMES or hostname.endswith(".local") or hostname.endswith(".internal"):
        raise ValidationError("Access to local or internal hostnames is forbidden.")

    # Reject raw IP addresses pointing to internal/private networks (or any raw IP).
    try:
        ip_obj = ipaddress.ip_address(hostname)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        raise ValidationError("Direct IP address URLs are not permitted for security reasons.")

    # Enforce approved media domain allowlist.
    if not _is_domain_allowed(hostname, settings.allowed_domain_list):
        raise ValidationError(
            f"Domain '{hostname}' is not on the approved sources list. "
            "Supported sources include YouTube, Vimeo, SoundCloud, Internet Archive, and Wikimedia Commons."
        )

    # DNS-based SSRF check: ensure hostname does not resolve to private/internal IP.
    if resolve_dns:
        try:
            addr_info = socket.getaddrinfo(hostname, parsed.port or 443, proto=socket.IPPROTO_TCP)
            for entry in addr_info:
                resolved_ip = entry[4][0]
                if _is_ip_disallowed(resolved_ip):
                    raise ValidationError("Target domain resolved to a restricted IP address.")
        except socket.gaierror:
            # Do not leak internal resolver errors; allow validation to continue or fail cleanly during fetch.
            pass

    return ValidatedURL(
        url=url,
        domain=hostname,
        source_name=_match_source_name(hostname),
        is_sample=False,
    )


def validate_format_and_quality(media_type: str, output_format: str, quality: str) -> tuple[str, str, str]:
    """Validate media type, output format, and quality/bitrate against strict allowlists."""
    mtype = media_type.strip().lower()
    fmt = output_format.strip().lower().lstrip(".")
    qual = quality.strip().lower()

    if mtype == "audio":
        if fmt not in AUDIO_FORMATS:
            raise ValidationError(f"Invalid audio format '{fmt}'. Allowed: mp3, m4a, wav.")
        if qual not in ALLOWED_AUDIO_BITRATES:
            qual = "192k"
    elif mtype == "video":
        if fmt not in VIDEO_FORMATS:
            raise ValidationError(f"Invalid video format '{fmt}'. Allowed: mp4.")
        qual = VIDEO_QUALITY_ALIASES.get(qual, qual)
        if qual not in ALLOWED_VIDEO_QUALITIES:
            qual = "720p"
    else:
        raise ValidationError("media_type must be 'audio' or 'video'.")

    return mtype, fmt, qual


def sanitize_filename(name: str, fallback: str = "mediaflow_output") -> str:
    """Create a filesystem-safe basename without path separators or dangerous characters."""
    cleaned = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", "_", (name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ._")
    if not cleaned:
        cleaned = fallback
    return cleaned[:100]


def ensure_safe_path(base_dir: Path, target_path: Path) -> Path:
    """Prevent path traversal by asserting target_path resolves strictly inside base_dir."""
    base_resolved = base_dir.resolve()
    target_resolved = target_path.resolve()
    try:
        target_resolved.relative_to(base_resolved)
    except ValueError as exc:
        raise ValidationError("Unsafe file path detected (path traversal blocked).") from exc
    return target_resolved
