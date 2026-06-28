"""
Django admin registration for Media Downloader models.
"""

from django.contrib import admin
from .models import DownloadHistory, FavoriteVideo


@admin.register(DownloadHistory)
class DownloadHistoryAdmin(admin.ModelAdmin):
    list_display  = ('video_title', 'format_type', 'quality', 'file_size_human', 'status', 'created_at')
    list_filter   = ('format_type', 'status', 'created_at')
    search_fields = ('video_title', 'video_url', 'uploader')
    readonly_fields = ('created_at', 'file_size_human', 'duration_human')
    ordering      = ('-created_at',)


@admin.register(FavoriteVideo)
class FavoriteVideoAdmin(admin.ModelAdmin):
    list_display  = ('video_title', 'uploader', 'session_key', 'added_at')
    search_fields = ('video_title', 'uploader', 'video_url')
    ordering      = ('-added_at',)
