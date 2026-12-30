"""Media metadata extraction and authorized download service using yt-dlp & FFmpeg."""

import base64
from pathlib import Path
from typing import Callable, Optional

from backend.config import get_settings
from backend.schemas.schemas import MediaFormatOption, MediaInfoResponse
from backend.utils.helpers import format_duration
from backend.utils.validators import SAMPLE_MEDIA_CATALOG, ValidatedURL

try:
    import yt_dlp  # type: ignore

    YTDLP_AVAILABLE = True
except ImportError:
    yt_dlp = None
    YTDLP_AVAILABLE = False


class DownloadCancelledError(Exception):
    """Raised when a user cancels an active download job."""


def _make_sample_thumbnail(title: str, kind: str) -> str:
    """Return a sleek dark/red SVG data URI thumbnail for built-in demo samples."""
    badge = "HD VIDEO SAMPLE" if kind == "video" else "LOSSLESS AUDIO SAMPLE"
    short_title = title.replace("MediaFlow Pro Demo – ", "")[:42]
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360" viewBox="0 0 640 360">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#09090b"/>
      <stop offset="55%" stop-color="#18181b"/>
      <stop offset="100%" stop-color="#450a0a"/>
    </linearGradient>
    <linearGradient id="accent" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#e50914"/>
      <stop offset="100%" stop-color="#ff4d4f"/>
    </linearGradient>
  </defs>
  <rect width="640" height="360" fill="url(#bg)"/>
  <circle cx="520" cy="70" r="140" fill="#e50914" opacity="0.14"/>
  <rect x="42" y="42" width="168" height="30" rx="15" fill="url(#accent)"/>
  <text x="126" y="62" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="700" fill="#fff" text-anchor="middle" letter-spacing="1">{badge}</text>
  <polygon points="300,145 300,205 352,175" fill="#fff" opacity="0.9"/>
  <circle cx="320" cy="175" r="46" fill="none" stroke="#e50914" stroke-width="3" opacity="0.8"/>
  <text x="42" y="295" font-family="Segoe UI, Arial, sans-serif" font-size="24" font-weight="700" fill="#ffffff">{short_title}</text>
  <text x="42" y="325" font-family="Segoe UI, Arial, sans-serif" font-size="14" fill="#a1a1aa">MediaFlow Pro • Authorized Demo Media</text>
</svg>"""
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


def _default_format_options(duration_seconds: int) -> list[MediaFormatOption]:
    """Provide clean UI-friendly format options with estimated file sizes."""
    dur = max(10, int(duration_seconds or 180))
    return [
        MediaFormatOption(
            format_id="video-2160p",
            media_type="video",
            ext="mp4",
            quality="4k",
            filesize_bytes=int(dur * 850_000),
            note="4K Ultra HD MP4 (3840×2160)",
        ),
        MediaFormatOption(
            format_id="video-1440p",
            media_type="video",
            ext="mp4",
            quality="2k",
            filesize_bytes=int(dur * 520_000),
            note="2K QHD MP4 (2560×1440)",
        ),
        MediaFormatOption(
            format_id="video-1080p",
            media_type="video",
            ext="mp4",
            quality="1080p",
            filesize_bytes=int(dur * 280_000),
            note="Full HD MP4 (1920×1080)",
        ),
        MediaFormatOption(
            format_id="video-720p",
            media_type="video",
            ext="mp4",
            quality="720p",
            filesize_bytes=int(dur * 150_000),
            note="HD MP4 (1280×720)",
        ),
        MediaFormatOption(
            format_id="video-480p",
            media_type="video",
            ext="mp4",
            quality="480p",
            filesize_bytes=int(dur * 85_000),
            note="SD MP4 (854×480)",
        ),
        MediaFormatOption(
            format_id="video-360p",
            media_type="video",
            ext="mp4",
            quality="360p",
            filesize_bytes=int(dur * 50_000),
            note="Compact MP4 (640×360)",
        ),
        MediaFormatOption(
            format_id="video-240p",
            media_type="video",
            ext="mp4",
            quality="240p",
            filesize_bytes=int(dur * 30_000),
            note="Low MP4 (426×240)",
        ),
        MediaFormatOption(
            format_id="video-144p",
            media_type="video",
            ext="mp4",
            quality="144p",
            filesize_bytes=int(dur * 18_000),
            note="Data Saver MP4 (256×144)",
        ),
        MediaFormatOption(
            format_id="audio-mp3-320k",
            media_type="audio",
            ext="mp3",
            quality="320k",
            filesize_bytes=int(dur * 40_000),
            note="MP3 Studio Quality (320 kbps)",
        ),
        MediaFormatOption(
            format_id="audio-mp3-256k",
            media_type="audio",
            ext="mp3",
            quality="256k",
            filesize_bytes=int(dur * 32_000),
            note="MP3 High Quality (256 kbps)",
        ),
        MediaFormatOption(
            format_id="audio-mp3-192k",
            media_type="audio",
            ext="mp3",
            quality="192k",
            filesize_bytes=int(dur * 24_000),
            note="MP3 Standard Quality (192 kbps)",
        ),
        MediaFormatOption(
            format_id="audio-mp3-128k",
            media_type="audio",
            ext="mp3",
            quality="128k",
            filesize_bytes=int(dur * 16_000),
            note="MP3 Compact (128 kbps)",
        ),
        MediaFormatOption(
            format_id="audio-mp3-96k",
            media_type="audio",
            ext="mp3",
            quality="96k",
            filesize_bytes=int(dur * 12_000),
            note="MP3 Voice/Podcast (96 kbps)",
        ),
        MediaFormatOption(
            format_id="audio-mp3-64k",
            media_type="audio",
            ext="mp3",
            quality="64k",
            filesize_bytes=int(dur * 8_000),
            note="MP3 Data Saver (64 kbps)",
        ),
        MediaFormatOption(
            format_id="audio-m4a-256k",
            media_type="audio",
            ext="m4a",
            quality="256k",
            filesize_bytes=int(dur * 32_000),
            note="M4A AAC High Quality (256 kbps)",
        ),
        MediaFormatOption(
            format_id="audio-wav-lossless",
            media_type="audio",
            ext="wav",
            quality="320k",
            filesize_bytes=int(dur * 176_400),
            note="WAV PCM Uncompressed (44.1kHz Stereo)",
        ),
    ]


def _base_ydl_opts(
    is_youtube: bool = False,
    player_clients: Optional[list[str]] = None,
    timeout: int = 12,
    retries: int = 1,
) -> dict:
    """Build resilient yt-dlp options with JS runtimes and optional client overrides."""
    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": timeout,
        "retries": retries,
        "extractor_retries": retries,
        "cachedir": False,
        "js_runtimes": {
            "deno": {"path": None},
            "node": {"path": None},
        },
        "http_headers": {
            "Accept-Language": "en-US,en;q=0.9",
        },
    }
    if is_youtube and player_clients:
        opts["extractor_args"] = {
            "youtube": {
                "player_client": player_clients,
            }
        }
    return opts


def _is_youtube_url(url: str) -> bool:
    low = url.lower()
    return "youtube.com" in low or "youtu.be" in low


def _fetch_youtube_oembed(url: str) -> Optional[dict]:
    """Fast official YouTube oEmbed fallback for title, creator, and thumbnail."""
    import json
    from urllib.parse import quote
    from urllib.request import Request, urlopen

    oembed_url = f"https://www.youtube.com/oembed?url={quote(url, safe='')}&format=json"
    req = Request(oembed_url, headers={"User-Agent": "MediaFlowPro/1.0"})
    try:
        with urlopen(req, timeout=6) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    return None


def _is_bot_or_ip_block(exc: Exception) -> bool:
    msg = str(exc)
    return (
        "Sign in to confirm" in msg
        or "confirm you’re not a bot" in msg
        or "confirm you're not a bot" in msg
        or "Failed to extract any player response" in msg
    )


def _format_extraction_error(exc: Exception) -> str:
    msg = str(exc)
    if _is_bot_or_ip_block(exc):
        return (
            "YouTube blocked this cloud server IP with an automated-request check. "
            "Run MediaFlow Pro locally on your PC (http://127.0.0.1:8000) for YouTube downloads, "
            "or test with Vimeo, SoundCloud, Internet Archive, Wikimedia Commons, or sample://demo-video."
        )
    return msg


def _extract_info_with_timeout(
    url: str, ydl_opts: dict, timeout_seconds: float = 18.0
) -> Optional[dict]:
    """Run yt-dlp metadata extraction with a hard wall-clock timeout."""
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError

    def _run():
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            return ydl.extract_info(url, download=False)

    pool = ThreadPoolExecutor(max_workers=1)
    future = pool.submit(_run)
    try:
        return future.result(timeout=timeout_seconds)
    except FuturesTimeoutError as exc:
        future.cancel()
        raise TimeoutError(f"yt-dlp metadata lookup exceeded {timeout_seconds:.0f}s") from exc
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def fetch_media_info(validated: ValidatedURL) -> MediaInfoResponse:
    """Retrieve metadata for an authorized sample or supported remote URL."""
    settings = get_settings()

    if validated.is_sample:
        sample = SAMPLE_MEDIA_CATALOG[validated.sample_id]
        dur = sample["duration_seconds"]
        return MediaInfoResponse(
            url=validated.url,
            source_domain=validated.domain,
            source_name=validated.source_name,
            title=sample["title"],
            creator=sample["creator"],
            duration_seconds=dur,
            duration_formatted=format_duration(dur),
            thumbnail_url=_make_sample_thumbnail(sample["title"], sample["kind"]),
            description=sample["description"],
            is_sample=True,
            formats=_default_format_options(dur),
        )

    if not YTDLP_AVAILABLE:
        raise RuntimeError("yt-dlp is not installed on this server.")

    is_yt = _is_youtube_url(validated.url)
    # Use yt-dlp's native default clients (tv/visionos/web_safari + EJS JS solver).
    # Avoid forcing android/ios/android_vr because they trigger GVS PO-token 403s in 2026+ releases.
    attempts: list[tuple[Optional[list[str]], float]] = (
        [(None, 22.0)] if is_yt else [(None, 16.0)]
    )

    info = None
    last_exc: Optional[Exception] = None
    for clients, wall_timeout in attempts:
        ydl_opts = _base_ydl_opts(
            is_youtube=is_yt,
            player_clients=clients,
            timeout=12,
            retries=1,
        )
        ydl_opts["skip_download"] = True
        ydl_opts["extract_flat"] = False
        try:
            info = _extract_info_with_timeout(
                validated.url, ydl_opts, timeout_seconds=wall_timeout
            )
            if info:
                break
        except Exception as exc:
            last_exc = exc
            if _is_bot_or_ip_block(exc):
                break
            continue

    if not info and is_yt:
        # Instant fallback to YouTube's public oEmbed API so preview never hangs.
        oembed = _fetch_youtube_oembed(validated.url)
        if oembed and oembed.get("title"):
            return MediaInfoResponse(
                url=validated.url,
                source_domain=validated.domain,
                source_name=validated.source_name,
                title=str(oembed.get("title", "YouTube Media")).strip(),
                creator=str(oembed.get("author_name", "YouTube Creator")).strip(),
                duration_seconds=0,
                duration_formatted="Auto",
                thumbnail_url=str(oembed.get("thumbnail_url", "")),
                description="Basic YouTube preview loaded (full stream details unavailable from this network).",
                is_sample=False,
                formats=_default_format_options(180),
            )

    if not info:
        if last_exc is not None:
            raise RuntimeError(_format_extraction_error(last_exc)) from last_exc
        raise RuntimeError("Could not retrieve media metadata from the provided URL.")

    duration = int(info.get("duration") or 0)
    if duration > settings.MAX_DURATION_SECONDS:
        raise ValueError(
            f"Media duration ({format_duration(duration)}) exceeds server limit "
            f"({format_duration(settings.MAX_DURATION_SECONDS)})."
        )

    title = (info.get("title") or "Untitled Media").strip()
    creator = (info.get("uploader") or info.get("channel") or "Unknown Creator").strip()
    thumbnail = info.get("thumbnail") or ""
    description = (info.get("description") or "")[:500]

    # Build format list combining real detected video heights with our supported conversion targets.
    formats = _default_format_options(duration)
    raw_formats = info.get("formats") or []
    best_by_height: dict[int, int] = {}
    for rf in raw_formats:
        h = rf.get("height")
        sz = rf.get("filesize") or rf.get("filesize_approx")
        if h in {144, 240, 360, 480, 720, 1080, 1440, 2160} and sz:
            best_by_height[h] = max(best_by_height.get(h, 0), int(sz))

    quality_heights = {"4k": 2160, "2k": 1440}
    for opt in formats:
        if opt.media_type == "video":
            h_val = quality_heights.get(opt.quality)
            if h_val is None:
                h_val = int(opt.quality.removesuffix("p"))
            if h_val in best_by_height:
                opt.filesize_bytes = best_by_height[h_val]

    return MediaInfoResponse(
        url=validated.url,
        source_domain=validated.domain,
        source_name=validated.source_name,
        title=title,
        creator=creator,
        duration_seconds=duration,
        duration_formatted=format_duration(duration),
        thumbnail_url=thumbnail,
        description=description,
        is_sample=False,
        formats=formats,
    )


def download_remote_media(
    url: str,
    output_stem: Path,
    media_type: str,
    output_format: str,
    quality: str,
    progress_callback: Callable[[float, str], None],
    is_cancelled: Callable[[], bool],
) -> Path:
    """Download and convert permitted remote media using yt-dlp + FFmpeg."""
    if not YTDLP_AVAILABLE:
        raise RuntimeError("yt-dlp is not installed on this server.")

    settings = get_settings()

    stream_state = {"finished_count": 0}

    def _hook(d: dict) -> None:
        if is_cancelled():
            raise DownloadCancelledError("Download cancelled by user.")
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            ratio = min(1.0, max(0.0, downloaded / total)) if total > 0 else 0.45

            if media_type == "video":
                # Keep progress strictly monotonic across video stream + audio stream.
                if stream_state["finished_count"] == 0:
                    pct = 20.0 + ratio * 38.0  # 20% -> 58%
                    stage = "Downloading video stream"
                else:
                    pct = 58.0 + ratio * 30.0  # 58% -> 88%
                    stage = "Downloading audio stream"
            else:
                pct = 20.0 + ratio * 68.0  # 20% -> 88%
                stage = "Downloading audio stream"

            speed = d.get("speed")
            speed_txt = f"{speed / (1024 * 1024):.1f} MB/s" if speed else "fetching..."
            progress_callback(round(pct, 1), f"{stage} ({speed_txt})")
        elif status == "finished":
            stream_state["finished_count"] += 1
            if media_type == "video" and stream_state["finished_count"] == 1:
                progress_callback(58.0, "Video stream ready, fetching audio...")
            else:
                progress_callback(90.0, "Processing & merging with FFmpeg...")

    outtmpl = f"{output_stem}.%(ext)s"
    is_yt = _is_youtube_url(url)
    # Use yt-dlp's native default clients first, with tv fallback only if needed.
    client_attempts: list[Optional[list[str]]] = (
        [None, ["tv"]]
        if is_yt
        else [None]
    )

    last_exc: Optional[Exception] = None
    succeeded = False
    for idx, clients in enumerate(client_attempts):
        if is_cancelled():
            raise DownloadCancelledError("Download cancelled by user.")
        # Clean partial files from any previous failed client attempt.
        for leftover in output_stem.parent.glob(f"{output_stem.name}.*"):
            if leftover.suffix.lower() in {".part", ".ytdl", ".tmp"}:
                leftover.unlink(missing_ok=True)

        progress_callback(
            18.0 if idx == 0 else 22.0,
            "Resolving media stream..." if idx == 0 else "Trying alternate stream client...",
        )

        ydl_opts = _base_ydl_opts(
            is_youtube=is_yt,
            player_clients=clients,
            timeout=15 if idx == 0 else 10,
            retries=1 if idx == 0 else 0,
        )
        ydl_opts.update(
            {
                "outtmpl": outtmpl,
                "max_filesize": settings.max_file_size_bytes,
                "progress_hooks": [_hook],
            }
        )

        if media_type == "audio":
            bitrate_num = quality.rstrip("k") if quality.endswith("k") else "192"
            ydl_opts["format"] = "bestaudio/best"
            postprocessor: dict = {
                "key": "FFmpegExtractAudio",
                "preferredcodec": output_format,
            }
            if output_format in {"mp3", "m4a"}:
                postprocessor["preferredquality"] = bitrate_num
            ydl_opts["postprocessors"] = [postprocessor]
        else:
            height = int(quality.rstrip("p")) if quality.endswith("p") else 720
            ydl_opts["format"] = (
                f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/"
                f"bestvideo[height<={height}]+bestaudio/"
                f"best[height<={height}]/best"
            )
            ydl_opts["merge_output_format"] = "mp4"

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])
            succeeded = True
            break
        except DownloadCancelledError:
            raise
        except Exception as exc:
            last_exc = exc
            # Fail fast if the remote platform is blocking this server IP.
            if _is_bot_or_ip_block(exc):
                break
            continue

    if not succeeded:
        if last_exc is not None:
            raise RuntimeError(_format_extraction_error(last_exc)) from last_exc
        raise RuntimeError("Output file was not produced after processing.")

    expected = output_stem.with_suffix(f".{output_format}")
    if expected.exists():
        return expected

    # Fallback: locate final media file sharing the UUID stem (ignoring temp suffixes).
    matches = [
        p
        for p in output_stem.parent.glob(f"{output_stem.name}.*")
        if p.is_file() and p.suffix.lower() not in {".part", ".ytdl", ".tmp"}
    ]
    if matches:
        return matches[0]

    raise RuntimeError("Output file was not produced after processing.")
