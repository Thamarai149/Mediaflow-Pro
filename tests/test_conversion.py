"""End-to-end FFmpeg media conversion tests (authorized local sample generation)."""

import shutil
from pathlib import Path

import pytest

from backend.services.ffmpeg_service import convert_media_with_ffmpeg, generate_authorized_sample


pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None,
    reason="FFmpeg is not installed on this machine",
)


def test_generate_and_convert_audio_formats(tmp_path: Path):
    mp3_path = tmp_path / "sample.mp3"
    generate_authorized_sample(mp3_path, "audio", "mp3", "192k", duration_seconds=3)
    assert mp3_path.exists() and mp3_path.stat().st_size > 1000

    wav_path = tmp_path / "converted.wav"
    convert_media_with_ffmpeg(mp3_path, wav_path, "wav")
    assert wav_path.exists() and wav_path.stat().st_size > mp3_path.stat().st_size

    m4a_path = tmp_path / "converted.m4a"
    convert_media_with_ffmpeg(mp3_path, m4a_path, "m4a", quality="128k")
    assert m4a_path.exists() and m4a_path.stat().st_size > 1000


def test_generate_mp4_sample_video(tmp_path: Path):
    mp4_path = tmp_path / "sample_360p.mp4"
    generate_authorized_sample(mp4_path, "video", "mp4", "360p", duration_seconds=3)
    assert mp4_path.exists() and mp4_path.stat().st_size > 5000
