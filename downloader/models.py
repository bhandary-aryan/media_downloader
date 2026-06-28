"""
Models for the Media Downloader application.
Tracks download history and statistics.
"""

from django.db import models
from django.utils import timezone


class DownloadHistory(models.Model):
    """Records each download attempt for statistics and history display."""

    FORMAT_CHOICES = [
        ('mp4', 'MP4 Video'),
        ('mp3', 'MP3 Audio'),
        ('webm', 'WebM Video'),
    ]

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('success', 'Success'),
        ('failed', 'Failed'),
    ]

    video_url = models.URLField(max_length=500, verbose_name="Video URL")
    video_title = models.CharField(max_length=500, blank=True, verbose_name="Video Title")
    video_thumbnail = models.URLField(max_length=500, blank=True, verbose_name="Thumbnail URL")
    uploader = models.CharField(max_length=200, blank=True, verbose_name="Uploader")
    duration = models.PositiveIntegerField(null=True, blank=True, verbose_name="Duration (seconds)")
    format_type = models.CharField(max_length=10, choices=FORMAT_CHOICES, verbose_name="Format")
    quality = models.CharField(max_length=50, blank=True, verbose_name="Quality")
    file_size = models.BigIntegerField(null=True, blank=True, verbose_name="File Size (bytes)")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending', verbose_name="Status")
    session_key = models.CharField(max_length=40, blank=True, verbose_name="Session Key")
    created_at = models.DateTimeField(default=timezone.now, verbose_name="Created At")
    error_message = models.TextField(blank=True, verbose_name="Error Message")

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Download History"
        verbose_name_plural = "Download Histories"

    def __str__(self) -> str:
        return f"{self.video_title or self.video_url} — {self.format_type} {self.quality}"

    @property
    def file_size_human(self) -> str:
        """Return human-readable file size."""
        if not self.file_size:
            return "Unknown"
        size = self.file_size
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size < 1024:
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} TB"

    @property
    def duration_human(self) -> str:
        """Return human-readable duration."""
        if not self.duration:
            return "Unknown"
        minutes, seconds = divmod(self.duration, 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours}:{minutes:02d}:{seconds:02d}"
        return f"{minutes}:{seconds:02d}"


class FavoriteVideo(models.Model):
    """Stores user-favorited videos per session."""

    video_url = models.URLField(max_length=500)
    video_title = models.CharField(max_length=500)
    video_thumbnail = models.URLField(max_length=500, blank=True)
    uploader = models.CharField(max_length=200, blank=True)
    duration = models.PositiveIntegerField(null=True, blank=True)
    session_key = models.CharField(max_length=40)
    added_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-added_at']
        unique_together = [('video_url', 'session_key')]
        verbose_name = "Favorite Video"
        verbose_name_plural = "Favorite Videos"

    def __str__(self) -> str:
        return f"{self.video_title} (Session: {self.session_key[:8]}...)"
