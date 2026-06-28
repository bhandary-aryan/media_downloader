"""
Views for the Media Downloader application.
"""

import logging
import threading
from pathlib import Path

from django.conf import settings
from django.http import (
    FileResponse,
    HttpRequest,
    HttpResponse,
    JsonResponse,
    StreamingHttpResponse,
)
from django.shortcuts import render
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import csrf_protect

from .forms import URLFetchForm, DownloadForm
from .models import DownloadHistory, FavoriteVideo
from .utils import (
    check_rate_limit,
    delete_temp_file,
    download_audio,
    download_video,
    fetch_video_info,
    sanitise_filename,
    validate_url,
)

logger = logging.getLogger(__name__)
DOWNLOADS_DIR = Path(settings.DOWNLOADS_DIR)


# ---------------------------------------------------------------------------
# Streaming file helper
# ---------------------------------------------------------------------------

def _stream_and_delete(file_path: Path, chunk_size: int = 8192):
    """
    Generator that yields *file_path* in chunks then deletes it.

    Using a generator + StreamingHttpResponse ensures the file handle
    is closed and the temp file is removed even if the client disconnects.
    """
    try:
        with open(file_path, 'rb') as fh:
            while True:
                chunk = fh.read(chunk_size)
                if not chunk:
                    break
                yield chunk
    finally:
        delete_temp_file(file_path)


# ---------------------------------------------------------------------------
# Home / Index
# ---------------------------------------------------------------------------

def index(request: HttpRequest) -> HttpResponse:
    """
    Render the landing page with the URL input form.

    Also provides recent download history and favourite videos
    scoped to the current session.
    """
    if not request.session.session_key:
        request.session.create()

    session_key: str = request.session.session_key

    recent_downloads = DownloadHistory.objects.filter(
        session_key=session_key,
        status='success',
    )[:8]

    favourites = FavoriteVideo.objects.filter(session_key=session_key)[:6]

    stats = {
        'total': DownloadHistory.objects.filter(status='success').count(),
        'session': DownloadHistory.objects.filter(
            session_key=session_key, status='success'
        ).count(),
    }

    context = {
        'form': URLFetchForm(),
        'recent_downloads': recent_downloads,
        'favourites': favourites,
        'stats': stats,
    }
    return render(request, 'downloader/index.html', context)


# ---------------------------------------------------------------------------
# Fetch Video Metadata (AJAX)
# ---------------------------------------------------------------------------

@require_http_methods(['POST'])
@csrf_protect
def fetch_info(request: HttpRequest) -> JsonResponse:
    """
    AJAX endpoint: validate the URL and return video metadata + formats.

    Returns JSON with keys: success, data (on success), error (on failure).
    """
    form = URLFetchForm(request.POST)

    if not form.is_valid():
        errors = '; '.join(
            e for field_errors in form.errors.values() for e in field_errors
        )
        return JsonResponse({'success': False, 'error': errors}, status=400)

    url: str = form.cleaned_data['url']

    try:
        info = fetch_video_info(url)
    except ValueError as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=422)
    except RuntimeError as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=503)

    return JsonResponse({'success': True, 'data': info})


# ---------------------------------------------------------------------------
# Download MP4
# ---------------------------------------------------------------------------

@require_http_methods(['POST'])
@csrf_protect
def download_mp4(request: HttpRequest) -> HttpResponse:
    """
    Download a video in MP4 format and stream it to the user's browser.
    Uses a streaming generator so the temp file is always cleaned up.
    """
    if not check_rate_limit(request.session):
        return JsonResponse(
            {'success': False, 'error': 'Rate limit exceeded. Please wait before downloading again.'},
            status=429,
        )

    form = DownloadForm(request.POST)
    if not form.is_valid():
        return JsonResponse({'success': False, 'error': 'Invalid form data.'}, status=400)

    url: str = form.cleaned_data['url']
    format_id: str = form.cleaned_data['format_id']
    quality_label: str = form.cleaned_data.get('quality_label', 'video')
    session_key: str = request.session.session_key or ''

    record = DownloadHistory.objects.create(
        video_url=url,
        format_type='mp4',
        quality=quality_label,
        session_key=session_key,
        status='pending',
    )

    file_path: Path | None = None
    try:
        file_path = download_video(url, format_id, DOWNLOADS_DIR)

        record.status = 'success'
        record.file_size = file_path.stat().st_size
        record.save(update_fields=['status', 'file_size'])

        safe_name = sanitise_filename(quality_label or 'video')
        download_name = f"media_downloader_{safe_name}.mp4"
        file_size = file_path.stat().st_size

        response = StreamingHttpResponse(
            _stream_and_delete(file_path),
            content_type='video/mp4',
        )
        response['Content-Disposition'] = f'attachment; filename="{download_name}"'
        response['Content-Length'] = file_size
        return response

    except (ValueError, RuntimeError, FileNotFoundError) as exc:
        record.status = 'failed'
        record.error_message = str(exc)
        record.save(update_fields=['status', 'error_message'])
        if file_path:
            delete_temp_file(file_path)
        return JsonResponse({'success': False, 'error': str(exc)}, status=422)

    except Exception as exc:
        logger.exception("Unexpected error during MP4 download: %s", exc)
        record.status = 'failed'
        record.error_message = str(exc)
        record.save(update_fields=['status', 'error_message'])
        if file_path:
            delete_temp_file(file_path)
        return JsonResponse(
            {'success': False, 'error': 'An unexpected error occurred.'},
            status=500,
        )


# ---------------------------------------------------------------------------
# Download MP3
# ---------------------------------------------------------------------------

@require_http_methods(['POST'])
@csrf_protect
def download_mp3(request: HttpRequest) -> HttpResponse:
    """
    Download audio in MP3 format at the requested bitrate.
    Uses a streaming generator so the temp file is always cleaned up.
    """
    if not check_rate_limit(request.session):
        return JsonResponse(
            {'success': False, 'error': 'Rate limit exceeded. Please wait before downloading again.'},
            status=429,
        )

    url: str = request.POST.get('url', '').strip()
    quality_label: str = request.POST.get('quality_label', '128 kbps')
    session_key: str = request.session.session_key or ''

    if not validate_url(url):
        return JsonResponse({'success': False, 'error': 'Invalid URL.'}, status=400)

    # Extract bitrate integer from label like "192 kbps"
    try:
        bitrate = int(quality_label.split()[0])
        if bitrate not in (64, 128, 192, 256, 320):
            bitrate = 128
    except (ValueError, IndexError):
        bitrate = 128

    record = DownloadHistory.objects.create(
        video_url=url,
        format_type='mp3',
        quality=quality_label,
        session_key=session_key,
        status='pending',
    )

    file_path: Path | None = None
    try:
        file_path = download_audio(url, bitrate, DOWNLOADS_DIR)

        record.status = 'success'
        record.file_size = file_path.stat().st_size
        record.save(update_fields=['status', 'file_size'])

        download_name = f"media_downloader_audio_{bitrate}kbps.mp3"
        file_size = file_path.stat().st_size

        response = StreamingHttpResponse(
            _stream_and_delete(file_path),
            content_type='audio/mpeg',
        )
        response['Content-Disposition'] = f'attachment; filename="{download_name}"'
        response['Content-Length'] = file_size
        return response

    except (ValueError, RuntimeError, FileNotFoundError) as exc:
        record.status = 'failed'
        record.error_message = str(exc)
        record.save(update_fields=['status', 'error_message'])
        if file_path:
            delete_temp_file(file_path)
        return JsonResponse({'success': False, 'error': str(exc)}, status=422)

    except Exception as exc:
        logger.exception("Unexpected error during MP3 download: %s", exc)
        record.status = 'failed'
        record.error_message = str(exc)
        record.save(update_fields=['status', 'error_message'])
        if file_path:
            delete_temp_file(file_path)
        return JsonResponse(
            {'success': False, 'error': 'An unexpected error occurred.'},
            status=500,
        )


# ---------------------------------------------------------------------------
# Favourites
# ---------------------------------------------------------------------------

@require_http_methods(['POST'])
@csrf_protect
def toggle_favourite(request: HttpRequest) -> JsonResponse:
    """Add or remove a video from the session's favourites list."""
    if not request.session.session_key:
        request.session.create()

    session_key: str = request.session.session_key
    url: str = request.POST.get('url', '').strip()
    title: str = request.POST.get('title', '')
    thumbnail: str = request.POST.get('thumbnail', '')
    uploader: str = request.POST.get('uploader', '')

    if not validate_url(url):
        return JsonResponse({'success': False, 'error': 'Invalid URL.'}, status=400)

    fav, created = FavoriteVideo.objects.get_or_create(
        video_url=url,
        session_key=session_key,
        defaults={
            'video_title': title,
            'video_thumbnail': thumbnail,
            'uploader': uploader,
        },
    )

    if not created:
        fav.delete()
        return JsonResponse({'success': True, 'action': 'removed'})

    return JsonResponse({'success': True, 'action': 'added'})


# ---------------------------------------------------------------------------
# About Page
# ---------------------------------------------------------------------------

def about(request: HttpRequest) -> HttpResponse:
    """Render the About page."""
    return render(request, 'downloader/about.html')


# ---------------------------------------------------------------------------
# Error Page
# ---------------------------------------------------------------------------

def error_page(request: HttpRequest) -> HttpResponse:
    """Render a generic error page."""
    return render(request, 'downloader/error.html', status=500)


# ---------------------------------------------------------------------------
# Clear History
# ---------------------------------------------------------------------------

@require_http_methods(['POST'])
@csrf_protect
def clear_history(request: HttpRequest) -> JsonResponse:
    """Delete all download history for the current session."""
    session_key: str = request.session.session_key or ''
    deleted, _ = DownloadHistory.objects.filter(session_key=session_key).delete()
    return JsonResponse({'success': True, 'deleted': deleted})


# ---------------------------------------------------------------------------
# Home / Index
# ---------------------------------------------------------------------------

def index(request: HttpRequest) -> HttpResponse:
    """
    Render the landing page with the URL input form.

    Also provides recent download history and favourite videos
    scoped to the current session.
    """
    if not request.session.session_key:
        request.session.create()

    session_key: str = request.session.session_key

    recent_downloads = DownloadHistory.objects.filter(
        session_key=session_key,
        status='success',
    )[:8]

    favourites = FavoriteVideo.objects.filter(session_key=session_key)[:6]

    stats = {
        'total': DownloadHistory.objects.filter(status='success').count(),
        'session': DownloadHistory.objects.filter(
            session_key=session_key, status='success'
        ).count(),
    }

    context = {
        'form': URLFetchForm(),
        'recent_downloads': recent_downloads,
        'favourites': favourites,
        'stats': stats,
    }
    return render(request, 'downloader/index.html', context)


# ---------------------------------------------------------------------------
# Fetch Video Metadata (AJAX)
# ---------------------------------------------------------------------------

@require_http_methods(['POST'])
@csrf_protect
def fetch_info(request: HttpRequest) -> JsonResponse:
    """
    AJAX endpoint: validate the URL and return video metadata + formats.

    Returns JSON with keys: success, data (on success), error (on failure).
    """
    form = URLFetchForm(request.POST)

    if not form.is_valid():
        errors = '; '.join(
            e for field_errors in form.errors.values() for e in field_errors
        )
        return JsonResponse({'success': False, 'error': errors}, status=400)

    url: str = form.cleaned_data['url']

    try:
        info = fetch_video_info(url)
    except ValueError as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=422)
    except RuntimeError as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=503)

    return JsonResponse({'success': True, 'data': info})


# ---------------------------------------------------------------------------
# Download MP4
# ---------------------------------------------------------------------------

@require_http_methods(['POST'])
@csrf_protect
def download_mp4(request: HttpRequest) -> HttpResponse:
    """
    Download a video in MP4 format and stream it to the user's browser.

    On success, sends the file as an attachment and schedules deletion.
    """
    if not check_rate_limit(request.session):
        return JsonResponse(
            {'success': False, 'error': 'Rate limit exceeded. Please wait before downloading again.'},
            status=429,
        )

    form = DownloadForm(request.POST)
    if not form.is_valid():
        return JsonResponse({'success': False, 'error': 'Invalid form data.'}, status=400)

    url: str = form.cleaned_data['url']
    format_id: str = form.cleaned_data['format_id']
    quality_label: str = form.cleaned_data.get('quality_label', 'video')
    session_key: str = request.session.session_key or ''

    record = DownloadHistory.objects.create(
        video_url=url,
        format_type='mp4',
        quality=quality_label,
        session_key=session_key,
        status='pending',
    )

    file_path: Path | None = None
    try:
        file_path = download_video(url, format_id, DOWNLOADS_DIR)

        # Update record with file info
        record.status = 'success'
        record.file_size = file_path.stat().st_size
        record.save(update_fields=['status', 'file_size'])

        safe_name = sanitise_filename(quality_label or 'video')
        download_name = f"media_downloader_{safe_name}.mp4"

        response = FileResponse(
            open(file_path, 'rb'),
            content_type='video/mp4',
            as_attachment=True,
            filename=download_name,
        )
        response['Content-Length'] = file_path.stat().st_size

        # Schedule file deletion after response is sent
        # Django's FileResponse closes the file handle; we delete after
        def _cleanup(file_path=file_path):
            delete_temp_file(file_path)

        response.close = lambda f=file_path: (
            FileResponse.close(response),  # type: ignore[arg-type]
            delete_temp_file(f),
        )

        return response

    except (ValueError, RuntimeError, FileNotFoundError) as exc:
        record.status = 'failed'
        record.error_message = str(exc)
        record.save(update_fields=['status', 'error_message'])
        if file_path:
            delete_temp_file(file_path)
        return JsonResponse({'success': False, 'error': str(exc)}, status=422)

    except Exception as exc:
        logger.exception("Unexpected error during MP4 download: %s", exc)
        record.status = 'failed'
        record.error_message = str(exc)
        record.save(update_fields=['status', 'error_message'])
        if file_path:
            delete_temp_file(file_path)
        return JsonResponse(
            {'success': False, 'error': 'An unexpected error occurred.'},
            status=500,
        )


# ---------------------------------------------------------------------------
# Download MP3
# ---------------------------------------------------------------------------

@require_http_methods(['POST'])
@csrf_protect
def download_mp3(request: HttpRequest) -> HttpResponse:
    """
    Download audio in MP3 format at the requested bitrate.

    On success, streams the MP3 file to the browser and deletes the temp file.
    """
    if not check_rate_limit(request.session):
        return JsonResponse(
            {'success': False, 'error': 'Rate limit exceeded. Please wait before downloading again.'},
            status=429,
        )

    url: str = request.POST.get('url', '').strip()
    quality_label: str = request.POST.get('quality_label', '128 kbps')
    session_key: str = request.session.session_key or ''

    if not validate_url(url):
        return JsonResponse({'success': False, 'error': 'Invalid URL.'}, status=400)

    # Extract bitrate integer from label like "192 kbps"
    try:
        bitrate = int(quality_label.split()[0])
        if bitrate not in (64, 128, 192, 256, 320):
            bitrate = 128
    except (ValueError, IndexError):
        bitrate = 128

    record = DownloadHistory.objects.create(
        video_url=url,
        format_type='mp3',
        quality=quality_label,
        session_key=session_key,
        status='pending',
    )

    file_path: Path | None = None
    try:
        file_path = download_audio(url, bitrate, DOWNLOADS_DIR)

        record.status = 'success'
        record.file_size = file_path.stat().st_size
        record.save(update_fields=['status', 'file_size'])

        download_name = f"media_downloader_audio_{bitrate}kbps.mp3"
        response = FileResponse(
            open(file_path, 'rb'),
            content_type='audio/mpeg',
            as_attachment=True,
            filename=download_name,
        )
        response['Content-Length'] = file_path.stat().st_size

        # Cleanup after streaming
        response.close = lambda f=file_path: (
            FileResponse.close(response),  # type: ignore[arg-type]
            delete_temp_file(f),
        )

        return response

    except (ValueError, RuntimeError, FileNotFoundError) as exc:
        record.status = 'failed'
        record.error_message = str(exc)
        record.save(update_fields=['status', 'error_message'])
        if file_path:
            delete_temp_file(file_path)
        return JsonResponse({'success': False, 'error': str(exc)}, status=422)

    except Exception as exc:
        logger.exception("Unexpected error during MP3 download: %s", exc)
        record.status = 'failed'
        record.error_message = str(exc)
        record.save(update_fields=['status', 'error_message'])
        if file_path:
            delete_temp_file(file_path)
        return JsonResponse(
            {'success': False, 'error': 'An unexpected error occurred.'},
            status=500,
        )


# ---------------------------------------------------------------------------
# Favourites
# ---------------------------------------------------------------------------

@require_http_methods(['POST'])
@csrf_protect
def toggle_favourite(request: HttpRequest) -> JsonResponse:
    """Add or remove a video from the session's favourites list."""
    if not request.session.session_key:
        request.session.create()

    session_key: str = request.session.session_key
    url: str = request.POST.get('url', '').strip()
    title: str = request.POST.get('title', '')
    thumbnail: str = request.POST.get('thumbnail', '')
    uploader: str = request.POST.get('uploader', '')

    if not validate_url(url):
        return JsonResponse({'success': False, 'error': 'Invalid URL.'}, status=400)

    fav, created = FavoriteVideo.objects.get_or_create(
        video_url=url,
        session_key=session_key,
        defaults={
            'video_title': title,
            'video_thumbnail': thumbnail,
            'uploader': uploader,
        },
    )

    if not created:
        fav.delete()
        return JsonResponse({'success': True, 'action': 'removed'})

    return JsonResponse({'success': True, 'action': 'added'})


# ---------------------------------------------------------------------------
# About Page
# ---------------------------------------------------------------------------

def about(request: HttpRequest) -> HttpResponse:
    """Render the About page."""
    return render(request, 'downloader/about.html')


# ---------------------------------------------------------------------------
# Error Page
# ---------------------------------------------------------------------------

def error_page(request: HttpRequest) -> HttpResponse:
    """Render a generic error page."""
    return render(request, 'downloader/error.html', status=500)


# ---------------------------------------------------------------------------
# Clear History
# ---------------------------------------------------------------------------

@require_http_methods(['POST'])
@csrf_protect
def clear_history(request: HttpRequest) -> JsonResponse:
    """Delete all download history for the current session."""
    session_key: str = request.session.session_key or ''
    deleted, _ = DownloadHistory.objects.filter(session_key=session_key).delete()
    return JsonResponse({'success': True, 'deleted': deleted})
