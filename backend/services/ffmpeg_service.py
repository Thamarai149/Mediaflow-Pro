"""Safe FFmpeg wrapper for authorized media conversion and demo sample generation.

SECURITY: Every invocation uses an explicit argument list with shell=False.
No user-provided text is ever interpolated into a shell command.
"""

import shutil
import subprocess
from pathlib import Path

from backend.utils.validators import (
    ALLOWED_AUDIO_BITRATES,
    AUDIO_FORMATS,
    VIDEO_FORMATS,
    ValidationError,
)


QUALITY_RESOLUTION = {
    "144p": (256, 144),
    "240p": (426, 240),
    "360p": (640, 360),
    "480p": (854, 480),
    "720p": (1280, 720),
    "1080p": (1920, 1080),
    "1440p": (2560, 1440),
    "2160p": (3840, 2160),
}


def get_ffmpeg_binary() -> str:
    binary = shutil.which("ffmpeg")
    if not binary:
        raise RuntimeError(
            "FFmpeg is not installed or not found on PATH. "
            "Please install FFmpeg to enable media conversion."
        )
    return binary


def convert_media_with_ffmpeg(
    input_path: Path,
    output_path: Path,
    output_format: str,
    quality: str = "192k",
    timeout: int = 300,
) -> Path:
    """Convert an authorized local media file using FFmpeg."""
    ffmpeg = get_ffmpeg_binary()
    fmt = output_format.lower().lstrip(".")

    if fmt in AUDIO_FORMATS:
        cmd = [ffmpeg, "-y", "-i", str(input_path), "-vn"]
        if fmt == "mp3":
            bitrate = quality if quality in ALLOWED_AUDIO_BITRATES else "192k"
            cmd += ["-codec:a", "libmp3lame", "-b:a", bitrate]
        elif fmt == "m4a":
            bitrate = quality if quality in ALLOWED_AUDIO_BITRATES else "192k"
            cmd += ["-codec:a", "aac", "-b:a", bitrate, "-movflags", "+faststart"]
        elif fmt == "wav":
            cmd += ["-codec:a", "pcm_s16le", "-ar", "44100", "-ac", "2"]
        cmd.append(str(output_path))
    elif fmt in VIDEO_FORMATS:
        cmd = [
            ffmpeg,
            "-y",
            "-i",
            str(input_path),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    else:
        raise ValidationError(f"Unsupported output format: {fmt}")

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        shell=False,
    )
    if result.returncode != 0 or not output_path.exists():
        err_tail = (result.stderr or "").strip()[-400:]
        raise RuntimeError(f"FFmpeg conversion failed: {err_tail}")
    return output_path


def generate_authorized_sample(
    output_path: Path,
    media_type: str,
    output_format: str,
    quality: str,
    duration_seconds: int = 8,
    timeout: int = 60,
) -> Path:
    """Generate a real playable authorized demo audio/video file using FFmpeg."""
    ffmpeg = get_ffmpeg_binary()
    dur = str(max(3, min(30, int(duration_seconds))))
    fmt = output_format.lower().lstrip(".")

    if media_type == "audio":
        # Smooth stereo harmonic tone (220Hz + 330Hz + 440Hz)
        lavfi = f"aevalsrc=0.25*sin(2*PI*220*t)+0.18*sin(2*PI*330*t)+0.12*sin(2*PI*440*t):s=44100:c=stereo:d={dur}"
        cmd = [ffmpeg, "-y", "-f", "lavfi", "-i", lavfi]
        if fmt == "mp3":
            bitrate = quality if quality in ALLOWED_AUDIO_BITRATES else "192k"
            cmd += ["-codec:a", "libmp3lame", "-b:a", bitrate]
        elif fmt == "m4a":
            bitrate = quality if quality in ALLOWED_AUDIO_BITRATES else "192k"
            cmd += ["-codec:a", "aac", "-b:a", bitrate, "-movflags", "+faststart"]
        elif fmt == "wav":
            cmd += ["-codec:a", "pcm_s16le", "-ar", "44100", "-ac", "2"]
        else:
            raise ValidationError(f"Unsupported audio format: {fmt}")
        cmd.append(str(output_path))
    else:
        width, height = QUALITY_RESOLUTION.get(quality, (1280, 720))
        # Generate visually clean SMPTE-like test video with subtle stereo audio
        video_src = f"testsrc2=size={width}x{height}:rate=24:duration={dur}"
        audio_src = f"sine=frequency=440:sample_rate=44100:duration={dur}"
        cmd = [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            video_src,
            "-f",
            "lavfi",
            "-i",
            audio_src,
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_path),
        ]

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        shell=False,
    )
    if result.returncode != 0 or not output_path.exists():
        err_tail = (result.stderr or "").strip()[-400:]
        raise RuntimeError(f"FFmpeg sample generation failed: {err_tail}")
    return output_path
