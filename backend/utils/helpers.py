"""Formatting, hashing, and QR code helpers."""

import base64
import hashlib
import io
import shutil
import subprocess
from typing import Tuple

import qrcode


def hash_url(url: str) -> str:
    """Return SHA-256 hex digest of a normalized URL."""
    return hashlib.sha256(url.strip().encode("utf-8")).hexdigest()


def format_duration(seconds: int | float | None) -> str:
    """Format seconds into MM:SS or HH:MM:SS."""
    total = max(0, int(seconds or 0))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours > 0:
        return f"{hours:d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def check_ffmpeg() -> Tuple[bool, str]:
    """Detect FFmpeg availability and return (available, version_string)."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return False, "not installed"
    try:
        proc = subprocess.run(
            [ffmpeg_bin, "-version"],
            capture_output=True,
            text=True,
            timeout=5,
            shell=False,
        )
        if proc.returncode == 0 and proc.stdout:
            first_line = proc.stdout.splitlines()[0].strip()
            return True, first_line[:80]
    except Exception:
        pass
    return False, "unavailable"


def generate_qr_data_url(text: str) -> str:
    """Generate a base64 PNG data URL for a QR code."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(text)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#111114", back_color="#ffffff")
    buf = io.BytesIO()
    img.save(buf)
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"
