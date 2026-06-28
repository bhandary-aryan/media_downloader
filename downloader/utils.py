"""
Utility functions for the Media Downloader application.

All yt-dlp interactions are isolated here to keep views clean.
"""

import os
import re
import shutil
import time
import logging
import unicodedata
from pathlib import Path
from typing import Optional

import yt_dlp
from django.conf import settings

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# FFmpeg Detection
# ---------------------------------------------------------------------------

def _find_ffmpeg() -> Optional[str]:
    """
    Return the directory containing ffmpeg/ffprobe binaries, or None.

    Search order:
    1. FFMPEG_LOCATION setting (explicit override in settings.py)
    2. PATH via shutil.which
    3. Common install locations on Linux / macOS / Windows
    """
    # 1. Explicit override in Django settings
    explicit = getattr(settings, 'FFMPEG_LOCATION', None)
    if explicit and Path(explicit).is_dir():
        return explicit

    # 2. Already on PATH
    ffmpeg_bin = shutil.which('ffmpeg') or shutil.which('ffmpeg.exe')
    if ffmpeg_bin:
        return str(Path(ffmpeg_bin).parent)

    # 3. Common fallback paths
    fallbacks = [
        '/usr/bin',
        '/usr/local/bin',
        '/opt/homebrew/bin',          # macOS Homebrew (Apple Silicon)
        '/opt/homebrew/sbin',
        '/usr/local/Cellar/ffmpeg',   # macOS Homebrew (Intel)
        r'C:\ffmpeg\bin',             # Windows common location
        r'C:\Program Files\ffmpeg\bin',
    ]
    for path in fallbacks:
        if Path(path).is_dir() and (
            Path(path, 'ffmpeg').exists()
            or Path(path, 'ffmpeg.exe').exists()
        ):
            return path

    return None


# Resolved once at import time; injected into every yt-dlp options dict.
FFMPEG_LOCATION: Optional[str] = _find_ffmpeg()

if FFMPEG_LOCATION:
    logger.info("FFmpeg found at: %s", FFMPEG_LOCATION)
else:
    logger.warning(
        "FFmpeg not found. MP3 downloads and stream-merging will be unavailable. "
        "Install FFmpeg and ensure it is on your PATH, or set FFMPEG_LOCATION in settings.py."
    )


# ---------------------------------------------------------------------------
# yt-dlp Base Options Builder
# ---------------------------------------------------------------------------

def _base_ydl_opts(**overrides) -> dict:
    """
    Return a yt-dlp options dict that always includes:
    - the global YTDLP_OPTIONS from settings
    - ffmpeg_location (when FFmpeg was found on the host)

    Any *overrides* are merged on top.
    """
    opts = dict(getattr(settings, 'YTDLP_OPTIONS', {
        'quiet': True,
        'no_warnings': True,
        'socket_timeout': 30,
    }))
    if FFMPEG_LOCATION:
        opts['ffmpeg_location'] = FFMPEG_LOCATION
    opts.update(overrides)
    return opts


# ---------------------------------------------------------------------------
# URL Validation
# ---------------------------------------------------------------------------

YOUTUBE_PATTERNS = [
    r'^https?://(www\.)?youtube\.com/watch\?.*v=[\w-]+',
    r'^https?://youtu\.be/[\w-]+',
    r'^https?://(www\.)?youtube\.com/shorts/[\w-]+',
    r'^https?://(www\.)?youtube\.com/embed/[\w-]+',
    r'^https?://m\.youtube\.com/watch\?.*v=[\w-]+',
]


def validate_url(url: str) -> bool:
    """
    Return True if *url* looks like a YouTube URL.

    Parameters
    ----------
    url : str
        The raw URL string provided by the user.

    Returns
    -------
    bool
        True when the URL matches a known YouTube pattern.
    """
    return any(re.match(pattern, url.strip()) for pattern in YOUTUBE_PATTERNS)


# ---------------------------------------------------------------------------
# Metadata Extraction
# ---------------------------------------------------------------------------

def fetch_video_info(url: str) -> dict:
    """
    Extract video metadata from *url* using yt-dlp.

    Returns a normalised dictionary ready for template rendering.
    Raises ``ValueError`` for invalid / unavailable videos and
    ``RuntimeError`` for network-level failures.

    Parameters
    ----------
    url : str
        A valid YouTube video URL.

    Returns
    -------
    dict
        Keys: title, thumbnail, duration, uploader, view_count,
              upload_date, description, formats, video_url.
    """
    if not validate_url(url):
        raise ValueError("Invalid YouTube URL.")

    ydl_opts = _base_ydl_opts(
        extract_flat=False,
        skip_download=True,
        noplaylist=True,
    )

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        error_msg = str(exc).lower()
        if 'private video' in error_msg:
            raise ValueError("This video is private and cannot be accessed.")
        if 'age' in error_msg and 'restricted' in error_msg:
            raise ValueError("This video is age-restricted and cannot be downloaded.")
        if 'not available' in error_msg or 'unavailable' in error_msg:
            raise ValueError("This video is not available (it may have been removed).")
        if 'sign in' in error_msg:
            raise ValueError("This video requires a sign-in and cannot be accessed.")
        logger.error("yt-dlp DownloadError for %s: %s", url, exc)
        raise ValueError(f"Could not fetch video: {exc}")
    except Exception as exc:
        logger.error("Unexpected error fetching %s: %s", url, exc)
        raise RuntimeError("A network error occurred. Please check your connection and try again.")

    if not info:
        raise ValueError("No information returned for this URL.")

    formats = get_formats(info)

    # Parse upload date from YYYYMMDD string
    raw_date: str = info.get('upload_date', '')
    if raw_date and len(raw_date) == 8:
        upload_date = f"{raw_date[6:8]}/{raw_date[4:6]}/{raw_date[:4]}"
    else:
        upload_date = raw_date or 'Unknown'

    return {
        'video_url': url,
        'title': info.get('title', 'Unknown Title'),
        'thumbnail': info.get('thumbnail', ''),
        'duration': info.get('duration', 0),
        'duration_human': _seconds_to_human(info.get('duration', 0)),
        'uploader': info.get('uploader') or info.get('channel', 'Unknown'),
        'view_count': _format_views(info.get('view_count', 0)),
        'upload_date': upload_date,
        'description': (info.get('description') or '')[:800],
        'formats': formats,
    }


def get_formats(info: dict) -> list[dict]:
    """
    Build a list of available download options from raw yt-dlp *info*.

    Generates:
    * All progressive MP4 video+audio streams up to 1080p
    * MP3 audio at common bitrates (transcoded)
    * Best available video+audio merged stream

    Parameters
    ----------
    info : dict
        Raw info dictionary from yt_dlp.extract_info().

    Returns
    -------
    list[dict]
        Each item contains: format_id, ext, resolution, fps,
        filesize, vcodec, acodec, has_audio, has_video, quality_label,
        display_name, format_type, bitrate.
    """
    raw_formats: list[dict] = info.get('formats', [])
    result: list[dict] = []
    seen_heights: set[int] = set()

    # --- MP4 video+audio streams -------------------------------------------
    video_heights = [144, 240, 360, 480, 720, 1080, 1440, 2160]

    for fmt in raw_formats:
        height: Optional[int] = fmt.get('height')
        ext: str = fmt.get('ext', '')
        vcodec: str = fmt.get('vcodec', 'none')
        acodec: str = fmt.get('acodec', 'none')

        # Accept formats that have both video and audio (progressive)
        has_video = vcodec and vcodec != 'none'
        has_audio = acodec and acodec != 'none'

        if (
            has_video
            and has_audio
            and ext in ('mp4', 'webm', 'm4v')
            and height in video_heights
            and height not in seen_heights
        ):
            seen_heights.add(height)
            result.append({
                'format_id': fmt['format_id'],
                'ext': 'mp4',
                'resolution': f"{height}p",
                'fps': fmt.get('fps') or 30,
                'filesize': fmt.get('filesize') or fmt.get('filesize_approx'),
                'filesize_human': _bytes_to_human(fmt.get('filesize') or fmt.get('filesize_approx')),
                'vcodec': _short_codec(vcodec),
                'acodec': _short_codec(acodec),
                'has_audio': True,
                'has_video': True,
                'quality_label': f"{height}p",
                'display_name': f"MP4 {height}p",
                'format_type': 'mp4',
                'bitrate': None,
                'height': height,
            })

    # --- Merged MP4 streams (video-only + best audio) -----------------------
    # For heights not yet covered, offer a "best" merged format
    for fmt in raw_formats:
        height = fmt.get('height')
        vcodec = fmt.get('vcodec', 'none')
        acodec = fmt.get('acodec', 'none')
        has_video = vcodec and vcodec != 'none'
        has_audio_track = acodec and acodec != 'none'

        if (
            has_video
            and not has_audio_track
            and height in video_heights
            and height not in seen_heights
        ):
            seen_heights.add(height)
            merged_id = f"{fmt['format_id']}+bestaudio/best"
            result.append({
                'format_id': merged_id,
                'ext': 'mp4',
                'resolution': f"{height}p",
                'fps': fmt.get('fps') or 30,
                'filesize': fmt.get('filesize') or fmt.get('filesize_approx'),
                'filesize_human': _bytes_to_human(fmt.get('filesize') or fmt.get('filesize_approx')),
                'vcodec': _short_codec(vcodec),
                'acodec': 'AAC',
                'has_audio': True,
                'has_video': True,
                'quality_label': f"{height}p",
                'display_name': f"MP4 {height}p",
                'format_type': 'mp4',
                'bitrate': None,
                'height': height,
            })

    # Sort MP4 by resolution
    result.sort(key=lambda x: x.get('height', 0))

    # --- MP3 audio options --------------------------------------------------
    mp3_bitrates = [64, 128, 192, 256, 320]
    for bitrate in mp3_bitrates:
        result.append({
            'format_id': f'bestaudio/best',
            'ext': 'mp3',
            'resolution': 'Audio Only',
            'fps': None,
            'filesize': None,
            'filesize_human': 'Varies',
            'vcodec': None,
            'acodec': 'MP3',
            'has_audio': True,
            'has_video': False,
            'quality_label': f'{bitrate} kbps',
            'display_name': f'MP3 {bitrate} kbps',
            'format_type': 'mp3',
            'bitrate': bitrate,
            'height': 0,
        })

    return result


# ---------------------------------------------------------------------------
# Download Functions
# ---------------------------------------------------------------------------

def download_video(url: str, format_id: str, output_dir: Path) -> Path:
    """
    Download a video stream (MP4) from *url* using *format_id*.

    Merges separate video/audio streams automatically when needed.
    Returns the absolute path to the downloaded file.

    Parameters
    ----------
    url : str
        YouTube video URL.
    format_id : str
        yt-dlp format ID (may include ``+bestaudio`` suffix for merging).
    output_dir : Path
        Directory to save the file in.

    Returns
    -------
    Path
        Absolute path of the downloaded MP4 file.
    """
    safe_timestamp = int(time.time() * 1000)
    output_template = str(output_dir / f"video_{safe_timestamp}.%(ext)s")

    # Merged streams (format_id contains '+') require FFmpeg to mux
    if '+' in format_id and not FFMPEG_LOCATION:
        raise ValueError(
            "FFmpeg is required to merge separate video and audio streams for this quality. "
            "Install FFmpeg from https://ffmpeg.org, ensure it is on your PATH, "
            "then restart the server. Alternatively, choose a lower quality that has "
            "combined audio+video in a single file."
        )

    ydl_opts = _base_ydl_opts(
        format=format_id,
        outtmpl=output_template,
        merge_output_format='mp4',
        noplaylist=True,
        postprocessors=[{
            'key': 'FFmpegVideoConvertor',
            'preferedformat': 'mp4',
        }],
    )

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)
    except yt_dlp.utils.DownloadError as exc:
        logger.error("Video download failed for %s: %s", url, exc)
        raise ValueError(f"Download failed: {exc}")
    except Exception as exc:
        logger.error("Unexpected download error for %s: %s", url, exc)
        raise RuntimeError("Download failed due to a network error.")

    # yt-dlp may change extension during merge; find the actual file
    base = Path(filename).stem
    for ext in ('mp4', 'mkv', 'webm', 'avi'):
        candidate = output_dir / f"{base}.{ext}"
        if candidate.exists():
            return candidate

    # Fallback: find newest file in output_dir
    files = sorted(output_dir.glob(f"video_{safe_timestamp}.*"), key=os.path.getmtime)
    if files:
        return files[-1]

    raise FileNotFoundError("Downloaded file could not be located.")


def download_audio(url: str, bitrate: int, output_dir: Path) -> Path:
    """
    Download and transcode audio to MP3 at *bitrate* kbps.

    Parameters
    ----------
    url : str
        YouTube video URL.
    bitrate : int
        Target MP3 bitrate in kbps (e.g. 128, 192, 320).
    output_dir : Path
        Directory to save the file in.

    Returns
    -------
    Path
        Absolute path of the downloaded MP3 file.
    """
    safe_timestamp = int(time.time() * 1000)
    output_template = str(output_dir / f"audio_{safe_timestamp}.%(ext)s")

    if not FFMPEG_LOCATION:
        raise ValueError(
            "FFmpeg is not installed or not found on PATH. "
            "MP3 conversion requires FFmpeg. "
            "Install it from https://ffmpeg.org and ensure it is on your system PATH, "
            "then restart the Django server."
        )

    ydl_opts = _base_ydl_opts(
        format='bestaudio/best',
        outtmpl=output_template,
        noplaylist=True,
        postprocessors=[{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': str(bitrate),
        }],
    )

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.extract_info(url, download=True)
    except yt_dlp.utils.DownloadError as exc:
        logger.error("Audio download failed for %s: %s", url, exc)
        raise ValueError(f"Audio download failed: {exc}")
    except Exception as exc:
        logger.error("Unexpected audio error for %s: %s", url, exc)
        raise RuntimeError("Audio download failed due to a network error.")

    # Find the resulting MP3 file
    mp3_files = sorted(
        output_dir.glob(f"audio_{safe_timestamp}*.mp3"),
        key=os.path.getmtime,
        reverse=True,
    )
    if mp3_files:
        return mp3_files[0]

    raise FileNotFoundError("MP3 file could not be located after download.")


# ---------------------------------------------------------------------------
# File Management
# ---------------------------------------------------------------------------

def delete_temp_file(file_path: Path) -> None:
    """
    Safely delete a temporary download file.

    Parameters
    ----------
    file_path : Path
        Path to the file to remove.
    """
    try:
        if file_path and file_path.exists():
            file_path.unlink()
            logger.info("Deleted temp file: %s", file_path)
    except OSError as exc:
        logger.warning("Could not delete temp file %s: %s", file_path, exc)


def sanitise_filename(name: str, max_length: int = 100) -> str:
    """
    Return a filesystem-safe version of *name*.

    Parameters
    ----------
    name : str
        Raw filename (e.g. video title).
    max_length : int
        Maximum character length of the result.

    Returns
    -------
    str
        Sanitised filename without extension.
    """
    # Normalise unicode characters
    name = unicodedata.normalize('NFKD', name)
    name = name.encode('ascii', 'ignore').decode('ascii')
    # Replace problematic characters
    name = re.sub(r'[^\w\s\-]', '', name)
    name = re.sub(r'[\s_]+', '_', name).strip('_')
    return name[:max_length] or 'download'


# ---------------------------------------------------------------------------
# Rate Limiting (session-based)
# ---------------------------------------------------------------------------

def check_rate_limit(session: dict) -> bool:
    """
    Check whether the current session has exceeded the download rate limit.

    Updates the session counters in-place.
    Returns True when the request is allowed, False when it is rate-limited.

    Parameters
    ----------
    session : dict
        Django session dictionary (request.session).

    Returns
    -------
    bool
        True if the download is permitted.
    """
    now = time.time()
    window = settings.RATE_LIMIT_WINDOW_SECONDS
    max_requests = settings.RATE_LIMIT_MAX_REQUESTS

    timestamps: list[float] = session.get('dl_timestamps', [])
    # Keep only timestamps within the current window
    timestamps = [t for t in timestamps if now - t < window]

    if len(timestamps) >= max_requests:
        session['dl_timestamps'] = timestamps
        return False

    timestamps.append(now)
    session['dl_timestamps'] = timestamps
    session.modified = True
    return True


# ---------------------------------------------------------------------------
# Private Helpers
# ---------------------------------------------------------------------------

def _seconds_to_human(seconds: Optional[int]) -> str:
    """Convert an integer seconds count to HH:MM:SS or MM:SS."""
    if not seconds:
        return '0:00'
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _format_views(views: Optional[int]) -> str:
    """Return a compact human-readable view count (e.g. 1.2M)."""
    if not views:
        return '0'
    if views >= 1_000_000_000:
        return f"{views / 1_000_000_000:.1f}B"
    if views >= 1_000_000:
        return f"{views / 1_000_000:.1f}M"
    if views >= 1_000:
        return f"{views / 1_000:.1f}K"
    return str(views)


def _bytes_to_human(size: Optional[int]) -> str:
    """Return human-readable file size string."""
    if not size:
        return 'Unknown'
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def _short_codec(codec: str) -> str:
    """Return a short display label for a codec string."""
    if not codec or codec == 'none':
        return '—'
    codec = codec.lower()
    if 'avc' in codec or 'h264' in codec:
        return 'H.264'
    if 'av01' in codec or 'av1' in codec:
        return 'AV1'
    if 'vp9' in codec:
        return 'VP9'
    if 'vp8' in codec:
        return 'VP8'
    if 'hevc' in codec or 'h265' in codec:
        return 'H.265'
    if 'opus' in codec:
        return 'Opus'
    if 'mp4a' in codec or 'aac' in codec:
        return 'AAC'
    if 'mp3' in codec:
        return 'MP3'
    return codec.upper()[:8]
