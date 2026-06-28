"""
URL configuration for the downloader app.
"""

from django.urls import path
from . import views

app_name = 'downloader'

urlpatterns = [
    path('', views.index, name='index'),
    path('fetch/', views.fetch_info, name='fetch_info'),
    path('download/mp4/', views.download_mp4, name='download_mp4'),
    path('download/mp3/', views.download_mp3, name='download_mp3'),
    path('favourites/toggle/', views.toggle_favourite, name='toggle_favourite'),
    path('history/clear/', views.clear_history, name='clear_history'),
    path('about/', views.about, name='about'),
    path('error/', views.error_page, name='error'),
]
