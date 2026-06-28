"""
Forms for the Media Downloader application.
"""

from django import forms
from django.core.exceptions import ValidationError
import re


class URLFetchForm(forms.Form):
    """Form for submitting a YouTube URL to fetch metadata."""

    url = forms.URLField(
        label="YouTube URL",
        max_length=500,
        widget=forms.URLInput(attrs={
            'class': 'form-control form-control-lg url-input',
            'placeholder': 'https://www.youtube.com/watch?v=xxxxxxxx',
            'id': 'youtube-url',
            'autocomplete': 'off',
            'spellcheck': 'false',
        }),
        help_text="Paste any YouTube video URL"
    )

    def clean_url(self) -> str:
        """Validate that the URL is a recognisable YouTube URL."""
        url: str = self.cleaned_data['url'].strip()

        youtube_patterns = [
            r'^https?://(www\.)?youtube\.com/watch\?.*v=[\w-]+',
            r'^https?://youtu\.be/[\w-]+',
            r'^https?://(www\.)?youtube\.com/shorts/[\w-]+',
            r'^https?://(www\.)?youtube\.com/embed/[\w-]+',
            r'^https?://m\.youtube\.com/watch\?.*v=[\w-]+',
        ]

        if not any(re.match(pattern, url) for pattern in youtube_patterns):
            raise ValidationError(
                "Please enter a valid YouTube URL. "
                "Example: https://www.youtube.com/watch?v=dQw4w9WgXcQ"
            )

        return url


class DownloadForm(forms.Form):
    """Form for initiating a download with a specific format ID."""

    url = forms.URLField(
        max_length=500,
        widget=forms.HiddenInput()
    )
    format_id = forms.CharField(
        max_length=50,
        widget=forms.HiddenInput()
    )
    format_type = forms.ChoiceField(
        choices=[('mp4', 'MP4'), ('mp3', 'MP3'), ('webm', 'WebM')],
        widget=forms.HiddenInput()
    )
    quality_label = forms.CharField(
        max_length=50,
        required=False,
        widget=forms.HiddenInput()
    )

    def clean_format_id(self) -> str:
        """Sanitise the format ID to prevent injection."""
        format_id: str = self.cleaned_data['format_id']
        if not re.match(r'^[\w\+\-\.]+$', format_id):
            raise ValidationError("Invalid format ID.")
        return format_id
