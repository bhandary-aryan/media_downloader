# Media Downloader

A production-quality full-stack Django web application for downloading YouTube videos
in MP4, MP3, and all other available formats.

> **Academic project** — built for the MSc Information Technology with Cloud Computing
> programme at the University of the West of Scotland, London Campus.

---

## Features

| Feature | Details |
|---|---|
| **Video Formats** | MP4 144p → 4K; auto-merges separate video+audio streams via FFmpeg |
| **Audio Formats** | MP3 64 / 128 / 192 / 256 / 320 kbps |
| **Metadata Panel** | Thumbnail, title, duration, uploader, view count, upload date, description |
| **Download History** | Session-scoped recent download log with one-click re-fetch |
| **Favourites** | Save videos per session; displayed on the homepage |
| **Dark / Light Mode** | Persisted in localStorage; toggleable via navbar button |
| **Drag & Drop URL** | Drop a URL onto the input card |
| **Keyboard Shortcuts** | Ctrl+K → focus URL input |
| **Rate Limiting** | Session-based: max 10 downloads per hour |
| **CSRF Protection** | All POST endpoints require a valid Django CSRF token |
| **Temp File Cleanup** | Files are deleted immediately after the browser download completes |

---

## Tech Stack

- **Python 3.13+**
- **Django 6** (compatible with Django 5+)
- **yt-dlp** — video/audio extraction engine
- **FFmpeg** — stream merging and audio transcoding
- **Bootstrap 5.3**
- **Vanilla JavaScript (ES6+)**
- **SQLite** (default; swap for PostgreSQL in production)

---

## Project Structure

```
media_downloader/
├── manage.py
├── requirements.txt
├── db.sqlite3                        # auto-created on first migrate
├── downloads/                        # temp download dir (auto-cleaned)
│
├── media_downloader_config/
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
│
└── downloader/
    ├── models.py          # DownloadHistory, FavoriteVideo
    ├── views.py           # index, fetch_info, download_mp4, download_mp3, …
    ├── urls.py
    ├── forms.py           # URLFetchForm, DownloadForm
    ├── utils.py           # validate_url, fetch_video_info, download_video, …
    ├── migrations/
    │
    ├── templates/downloader/
    │   ├── base.html
    │   ├── index.html
    │   ├── about.html
    │   └── error.html
    │
    └── static/downloader/
        ├── css/style.css
        └── js/
            ├── main.js    # theme toggle, navbar scroll, toast system
            └── app.js     # fetch form, format rendering, download logic
```

---

## Installation

### Prerequisites

- Python 3.13+
- pip
- **FFmpeg** installed and on your `PATH`
  - Ubuntu/Debian: `sudo apt install ffmpeg`
  - macOS: `brew install ffmpeg`
  - Windows: download from https://ffmpeg.org and add to PATH

### Steps

```bash
# 1. Clone or unzip the project
cd media_downloader

# 2. Create a virtual environment
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate

# 3. Install Python dependencies
pip install -r requirements.txt

# 4. Apply database migrations
python manage.py migrate

# 5. (Optional) create a superuser for the admin panel
python manage.py createsuperuser

# 6. Start the development server
python manage.py runserver
```

Open your browser at **http://127.0.0.1:8000**

---

## Configuration (settings.py)

| Setting | Default | Description |
|---|---|---|
| `DOWNLOADS_DIR` | `<BASE_DIR>/downloads` | Temporary storage for downloaded files |
| `MAX_DOWNLOAD_SIZE_MB` | `500` | Maximum allowed download size |
| `RATE_LIMIT_MAX_REQUESTS` | `10` | Max downloads per session per window |
| `RATE_LIMIT_WINDOW_SECONDS` | `3600` | Rate limit window (1 hour) |

---

## API Endpoints

| Method | URL | Description |
|---|---|---|
| `GET` | `/` | Home page |
| `POST` | `/fetch/` | Fetch video metadata (JSON) |
| `POST` | `/download/mp4/` | Download MP4 (file stream) |
| `POST` | `/download/mp3/` | Download MP3 (file stream) |
| `POST` | `/favourites/toggle/` | Add/remove favourite (JSON) |
| `POST` | `/history/clear/` | Clear session history (JSON) |
| `GET` | `/about/` | About page |

---

## Security Notes

- CSRF tokens are required on all POST requests.
- URL validation rejects non-YouTube URLs before any yt-dlp call.
- Format IDs are sanitised with a strict regex before use.
- Filenames are sanitised via `unicodedata.normalize` + regex substitution.
- Temp files are deleted from disk as soon as the browser download stream closes.
- Rate limiting prevents abuse of the download endpoint.

---

## Disclaimer

This tool is for **educational and academic use only**.
Downloading copyrighted material without the rights holder's permission may violate
copyright law and YouTube's Terms of Service. Always respect content creators' rights.

---

## Author

**Aryan Bhandari**
MSc Information Technology with Cloud Computing
University of the West of Scotland, London Campus

- GitHub: https://github.com/bhandary-aryan
- LinkedIn: https://linkedin.com/in/aryan-bhandari-a93871232
