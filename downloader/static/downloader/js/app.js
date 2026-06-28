/**
 * app.js
 * Core application logic for the Media Downloader index page.
 * Handles URL fetching, format rendering, and download triggers.
 *
 * Requires: window.MD_CONFIG (injected by index.html template)
 */

'use strict';

/* ============================================================
   CONSTANTS & DOM REFS
============================================================ */
const CONFIG = window.MD_CONFIG || {};

const $ = (id) => document.getElementById(id);

let currentVideoData = null;  // Holds the last successful fetch result
let isFavourited = false;

/* ============================================================
   INIT
============================================================ */
document.addEventListener('DOMContentLoaded', function () {
  initParticles();
  initFetchForm();
  initExampleButtons();
  initClearUrlButton();
  initDescriptionToggle();
  initCopyUrlButton();
  initFavButton();
  initFormatTabs();
  initRefetchButtons();
  initClearHistoryButton();
  initKeyboardShortcuts();
  initDragAndDrop();
});

/* ============================================================
   PARTICLES BACKGROUND
============================================================ */
function initParticles() {
  const canvas = document.createElement('canvas');
  const container = document.getElementById('particles');
  if (!container) return;

  container.appendChild(canvas);
  const ctx = canvas.getContext('2d');
  let particles = [];
  let raf;

  function resize() {
    canvas.width  = container.offsetWidth;
    canvas.height = container.offsetHeight;
  }

  function createParticles(count = 60) {
    particles = [];
    for (let i = 0; i < count; i++) {
      particles.push({
        x: Math.random() * canvas.width,
        y: Math.random() * canvas.height,
        r: Math.random() * 1.5 + 0.3,
        vx: (Math.random() - 0.5) * 0.3,
        vy: (Math.random() - 0.5) * 0.3,
        alpha: Math.random() * 0.5 + 0.1,
      });
    }
  }

  function draw() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    particles.forEach((p) => {
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(0, 212, 255, ${p.alpha})`;
      ctx.fill();

      p.x += p.vx;
      p.y += p.vy;

      if (p.x < 0) p.x = canvas.width;
      if (p.x > canvas.width) p.x = 0;
      if (p.y < 0) p.y = canvas.height;
      if (p.y > canvas.height) p.y = 0;
    });
    raf = requestAnimationFrame(draw);
  }

  resize();
  createParticles();
  draw();

  window.addEventListener('resize', () => {
    resize();
    createParticles();
  }, { passive: true });

  // Respect reduced motion
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    cancelAnimationFrame(raf);
    canvas.style.display = 'none';
  }
}

/* ============================================================
   URL FETCH FORM
============================================================ */
function initFetchForm() {
  const form    = document.getElementById('fetchForm');
  const urlInput = document.getElementById('youtubeUrl');
  if (!form || !urlInput) return;

  form.addEventListener('submit', async function (e) {
    e.preventDefault();
    const url = urlInput.value.trim();

    if (!url) {
      showToast('Please paste a YouTube URL first.', 'warning');
      urlInput.focus();
      return;
    }

    if (!isValidYouTubeUrl(url)) {
      showToast('That doesn\'t look like a valid YouTube URL.', 'error');
      urlInput.classList.add('is-invalid');
      return;
    }

    urlInput.classList.remove('is-invalid');
    await fetchVideoInfo(url);
  });

  urlInput.addEventListener('input', function () {
    urlInput.classList.remove('is-invalid');
  });
}

async function fetchVideoInfo(url) {
  showLoadingOverlay(true, 'Fetching video information...');
  setFetchBtnLoading(true);

  try {
    const resp = await fetch(CONFIG.fetchUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/x-www-form-urlencoded',
        'X-CSRFToken': CONFIG.csrfToken,
      },
      body: new URLSearchParams({ url }),
    });

    const data = await resp.json();

    if (!resp.ok || !data.success) {
      showToast(data.error || 'Failed to fetch video information.', 'error', 6000);
      return;
    }

    currentVideoData = data.data;
    renderVideoInfo(data.data);
    renderFormats(data.data.formats);
    showResultsSection(true);
    showToast('Video information loaded!', 'success');

    // Smooth scroll to results
    setTimeout(() => {
      const results = document.getElementById('resultsSection');
      results?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 150);

  } catch (err) {
    console.error('Fetch error:', err);
    showToast('Network error. Please check your connection.', 'error');
  } finally {
    showLoadingOverlay(false);
    setFetchBtnLoading(false);
  }
}

/* ============================================================
   VIDEO INFO RENDERING
============================================================ */
function renderVideoInfo(info) {
  const set = (id, val) => { const el = $(id); if (el) el.textContent = val; };

  $('videoTitle').textContent     = info.title      || '—';
  $('videoDuration').textContent  = info.duration_human || '0:00';
  $('videoDurationMeta').textContent = info.duration_human || '—';
  $('videoUploader').textContent  = info.uploader   || '—';
  $('videoViews').textContent     = info.view_count  || '—';
  $('videoDate').textContent      = info.upload_date || '—';

  const thumb = $('videoThumbnail');
  if (thumb && info.thumbnail) {
    thumb.src = info.thumbnail;
    thumb.alt = info.title;
  }

  const desc = $('videoDescription');
  if (desc) {
    desc.textContent = info.description || 'No description available.';
    desc.classList.remove('expanded');
  }

  const descToggle = $('descToggle');
  if (descToggle) {
    descToggle.textContent = 'Show more';
  }

  isFavourited = false;
  updateFavBtn(false);
}

/* ============================================================
   FORMAT CARDS RENDERING
============================================================ */
function renderFormats(formats) {
  const grid = $('formatsGrid');
  if (!grid) return;

  grid.innerHTML = '';

  if (!formats || formats.length === 0) {
    grid.innerHTML = '<div class="text-muted text-center py-5 col-12">No downloadable formats found for this video.</div>';
    return;
  }

  formats.forEach((fmt) => {
    const card = buildFormatCard(fmt);
    grid.appendChild(card);
  });
}

function buildFormatCard(fmt) {
  const isAudio = fmt.format_type === 'mp3';
  const isVideo = !isAudio;

  // Quality badge class
  const h = parseInt(fmt.quality_label) || 0;
  let badgeClass = '';
  if (h >= 2160) badgeClass = 'uhd';
  else if (h >= 1080) badgeClass = 'fhd';
  else if (h >= 720) badgeClass = 'hd';

  const card = document.createElement('div');
  card.className = 'format-card';
  card.dataset.formatType = fmt.format_type;

  card.innerHTML = `
    <div class="format-card-header">
      <div class="format-type-icon ${isAudio ? 'icon-mp3' : 'icon-mp4'}">
        <i class="bi ${isAudio ? 'bi-music-note-beamed' : 'bi-camera-video-fill'}"></i>
      </div>
      <span class="quality-badge ${badgeClass}">${fmt.quality_label}</span>
    </div>

    <div class="format-title">${escapeHtml(fmt.display_name)}</div>

    <div class="format-specs">
      ${isVideo ? `
        <div class="spec-row">
          <span class="spec-label">Resolution</span>
          <span class="spec-value">${fmt.resolution || '—'}</span>
        </div>
        <div class="spec-row">
          <span class="spec-label">FPS</span>
          <span class="spec-value">${fmt.fps || '—'}</span>
        </div>
        <div class="spec-row">
          <span class="spec-label">Video</span>
          <span class="spec-value">${fmt.vcodec || '—'}</span>
        </div>
        <div class="spec-row">
          <span class="spec-label">Audio</span>
          <span class="spec-value">${fmt.acodec || '—'}</span>
        </div>
      ` : `
        <div class="spec-row">
          <span class="spec-label">Format</span>
          <span class="spec-value">MP3</span>
        </div>
        <div class="spec-row">
          <span class="spec-label">Bitrate</span>
          <span class="spec-value">${fmt.bitrate ? fmt.bitrate + ' kbps' : '—'}</span>
        </div>
        <div class="spec-row">
          <span class="spec-label">Audio</span>
          <span class="spec-value">${fmt.acodec || 'MP3'}</span>
        </div>
      `}
      <div class="spec-row">
        <span class="spec-label">Size</span>
        <span class="spec-value">${fmt.filesize_human || 'Varies'}</span>
      </div>
    </div>

    <button class="btn-download" data-format-id="${escapeHtml(fmt.format_id)}"
            data-format-type="${fmt.format_type}"
            data-quality="${escapeHtml(fmt.quality_label)}"
            data-bitrate="${fmt.bitrate || ''}">
      <i class="bi bi-download me-1"></i>Download ${fmt.display_name}
    </button>
  `;

  const dlBtn = card.querySelector('.btn-download');
  dlBtn.addEventListener('click', handleDownload);

  return card;
}

/* ============================================================
   DOWNLOAD HANDLER
============================================================ */

// Active AbortController — replaced for each new download, null when idle.
let activeDownloadController = null;
// Button reference so finally block can restore it
let activeDownloadBtn = null;
let activeDownloadBtnOriginalText = '';

async function handleDownload(e) {
  const btn = e.currentTarget;
  const formatType = btn.dataset.formatType;
  const formatId   = btn.dataset.formatId;
  const quality    = btn.dataset.quality;
  const bitrate    = btn.dataset.bitrate;

  if (!currentVideoData) {
    showToast('No video loaded.', 'warning');
    return;
  }

  const url = currentVideoData.video_url;

  if (formatType === 'mp3') {
    await triggerDownload(CONFIG.downloadMp3Url, {
      url,
      quality_label: `${bitrate} kbps`,
    }, btn);
  } else {
    await triggerDownload(CONFIG.downloadMp4Url, {
      url,
      format_id:     formatId,
      format_type:   formatType,
      quality_label: quality,
    }, btn);
  }
}

async function triggerDownload(endpoint, params, btn) {
  // Create a fresh AbortController for this download
  activeDownloadController = new AbortController();
  const { signal } = activeDownloadController;

  // Track button so cancelDownload() can restore it
  activeDownloadBtn = btn;
  activeDownloadBtnOriginalText = btn.innerHTML;

  btn.disabled = true;
  btn.innerHTML = '<i class="bi bi-hourglass-split me-1"></i>Preparing...';
  showDownloadOverlay(true);

  let cancelled = false;

  try {
    const formData = new FormData();
    Object.entries(params).forEach(([k, v]) => formData.append(k, v));

    setDownloadStatusText('Connecting to server...');

    const resp = await fetch(endpoint, {
      method:  'POST',
      headers: { 'X-CSRFToken': CONFIG.csrfToken },
      body:    formData,
      signal,
    });

    if (!resp.ok) {
      let errMsg = 'Download failed.';
      try {
        const errData = await resp.json();
        errMsg = errData.error || errMsg;
      } catch (_) {}
      showToast(errMsg, 'error', 6000);
      return;
    }

    // Server returned JSON → it's an error response
    const contentType = resp.headers.get('content-type') || '';
    if (contentType.includes('application/json')) {
      const data = await resp.json();
      showToast(data.error || 'Download failed.', 'error', 6000);
      return;
    }

    // Stream the file body into a Blob
    setDownloadStatusText('Downloading file...');
    const blob = await resp.blob();

    // Extract filename from Content-Disposition header
    const disposition = resp.headers.get('Content-Disposition') || '';
    let filename = 'download';
    const match = disposition.match(/filename[^;=\n]*=(?:(['"])(.+?)\1|([^;\n]*))/i);
    if (match) {
      filename = (match[2] || match[3] || filename).replace(/^"|"$/g, '').trim();
    }

    // Trigger the browser Save-As dialog
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href     = blobUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(blobUrl), 2000);

    showToast('Download started! Check your downloads folder.', 'success');

  } catch (err) {
    if (err.name === 'AbortError') {
      cancelled = true;
      showToast('Download cancelled.', 'info', 3000);
    } else {
      console.error('Download error:', err);
      showToast('Download failed. Please try again.', 'error');
    }
  } finally {
    activeDownloadController = null;
    activeDownloadBtn = null;
    showDownloadOverlay(false);
    setDownloadStatusText('Preparing your download...');
    btn.disabled = false;
    btn.innerHTML = activeDownloadBtnOriginalText || btn.innerHTML;
    activeDownloadBtnOriginalText = '';
  }
}

/** Cancel the active download immediately. */
function cancelDownload() {
  if (!activeDownloadController) return;
  // Hide overlay right away — don't wait for finally
  showDownloadOverlay(false);
  activeDownloadController.abort();
  // Restore button immediately (finally will also fire but btn ref is cleared)
  if (activeDownloadBtn) {
    activeDownloadBtn.disabled = false;
    activeDownloadBtn.innerHTML = activeDownloadBtnOriginalText;
    activeDownloadBtn = null;
    activeDownloadBtnOriginalText = '';
  }
}

/* ============================================================
   FORMAT FILTER TABS
============================================================ */
function initFormatTabs() {
  const tabs = document.querySelectorAll('.format-tab');
  tabs.forEach((tab) => {
    tab.addEventListener('click', function () {
      tabs.forEach((t) => t.classList.remove('active'));
      this.classList.add('active');
      filterFormats(this.dataset.filter);
    });
  });
}

function filterFormats(filter) {
  const cards = document.querySelectorAll('.format-card');
  cards.forEach((card) => {
    const type = card.dataset.formatType;
    card.style.display = (filter === 'all' || filter === type) ? '' : 'none';
  });
}

/* ============================================================
   DESCRIPTION TOGGLE
============================================================ */
function initDescriptionToggle() {
  const toggle = $('descToggle');
  if (!toggle) return;
  toggle.addEventListener('click', function () {
    const desc = $('videoDescription');
    if (!desc) return;
    const expanded = desc.classList.toggle('expanded');
    this.textContent = expanded ? 'Show less' : 'Show more';
  });
}

/* ============================================================
   COPY URL BUTTON
============================================================ */
function initCopyUrlButton() {
  const btn = $('copyUrlBtn');
  if (!btn) return;
  btn.addEventListener('click', function () {
    if (!currentVideoData?.video_url) return;
    navigator.clipboard.writeText(currentVideoData.video_url)
      .then(() => showToast('URL copied to clipboard!', 'success', 2000))
      .catch(() => showToast('Could not copy URL.', 'warning'));
  });
}

/* ============================================================
   FAVOURITE BUTTON
============================================================ */
function initFavButton() {
  const btn = $('favBtn');
  if (!btn) return;
  btn.addEventListener('click', async function () {
    if (!currentVideoData) return;

    try {
      const formData = new FormData();
      formData.append('url',       currentVideoData.video_url);
      formData.append('title',     currentVideoData.title);
      formData.append('thumbnail', currentVideoData.thumbnail);
      formData.append('uploader',  currentVideoData.uploader);

      const resp = await fetch(CONFIG.toggleFavUrl, {
        method: 'POST',
        headers: { 'X-CSRFToken': CONFIG.csrfToken },
        body: formData,
      });

      const data = await resp.json();
      if (data.success) {
        isFavourited = data.action === 'added';
        updateFavBtn(isFavourited);
        showToast(
          isFavourited ? 'Added to favourites!' : 'Removed from favourites.',
          'info', 2500
        );
      }
    } catch (err) {
      console.error('Fav toggle error:', err);
    }
  });
}

function updateFavBtn(faved) {
  const btn  = $('favBtn');
  const icon = $('favIcon');
  if (!btn || !icon) return;
  btn.classList.toggle('is-fav', faved);
  icon.className = faved ? 'bi bi-heart-fill' : 'bi bi-heart';
}

/* ============================================================
   EXAMPLE URL BUTTONS
============================================================ */
function initExampleButtons() {
  document.querySelectorAll('.url-example-btn').forEach((btn) => {
    btn.addEventListener('click', function () {
      const urlInput = $('youtubeUrl');
      if (urlInput) {
        urlInput.value = this.dataset.url;
        urlInput.dispatchEvent(new Event('input'));
      }
    });
  });
}

/* ============================================================
   CLEAR URL BUTTON
============================================================ */
function initClearUrlButton() {
  const clearBtn = $('clearUrlBtn');
  const urlInput = $('youtubeUrl');
  if (!clearBtn || !urlInput) return;
  clearBtn.addEventListener('click', function () {
    urlInput.value = '';
    urlInput.focus();
    urlInput.dispatchEvent(new Event('input'));
  });
}

/* ============================================================
   REFETCH BUTTONS (history/favourites)
============================================================ */
function initRefetchButtons() {
  document.querySelectorAll('.refetch-btn').forEach((btn) => {
    btn.addEventListener('click', function () {
      const url = this.dataset.url;
      const urlInput = $('youtubeUrl');
      if (url && urlInput) {
        urlInput.value = url;
        window.scrollTo({ top: 0, behavior: 'smooth' });
        setTimeout(() => fetchVideoInfo(url), 400);
      }
    });
  });
}

/* ============================================================
   CLEAR HISTORY
============================================================ */
function initClearHistoryButton() {
  const btn = $('clearHistoryBtn');
  if (!btn) return;
  btn.addEventListener('click', async function () {
    if (!confirm('Clear your download history?')) return;
    try {
      const resp = await fetch(CONFIG.clearHistoryUrl, {
        method: 'POST',
        headers: { 'X-CSRFToken': CONFIG.csrfToken },
      });
      const data = await resp.json();
      if (data.success) {
        showToast('History cleared.', 'success');
        const list = document.querySelector('.history-list');
        if (list) list.closest('.col-lg-7')?.remove();
      }
    } catch (err) {
      console.error(err);
    }
  });
}

/* ============================================================
   KEYBOARD SHORTCUTS
============================================================ */
function initKeyboardShortcuts() {
  document.addEventListener('keydown', function (e) {
    // Ctrl/Cmd + K — focus URL input
    if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
      e.preventDefault();
      $('youtubeUrl')?.focus();
    }

    // Escape — cancel active download if one is running
    if (e.key === 'Escape' && activeDownloadController) {
      cancelDownload();
    }
  });
}

/* ============================================================
   DRAG AND DROP URL
============================================================ */
function initDragAndDrop() {
  const card = document.getElementById('urlCard');
  if (!card) return;

  card.addEventListener('dragover', function (e) {
    e.preventDefault();
    card.style.borderColor = 'var(--accent)';
    card.style.background  = 'rgba(0,212,255,0.05)';
  });

  card.addEventListener('dragleave', function () {
    card.style.borderColor = '';
    card.style.background  = '';
  });

  card.addEventListener('drop', function (e) {
    e.preventDefault();
    card.style.borderColor = '';
    card.style.background  = '';

    const text = e.dataTransfer.getData('text/plain') || '';
    const urlInput = $('youtubeUrl');
    if (text && urlInput) {
      urlInput.value = text.trim();
      urlInput.dispatchEvent(new Event('input'));
      showToast('URL dropped! Click Fetch to continue.', 'info', 3000);
    }
  });
}

/* ============================================================
   UI STATE HELPERS
============================================================ */
function showLoadingOverlay(show, text = 'Fetching video information...') {
  const overlay = $('loadingOverlay');
  if (!overlay) return;
  overlay.classList.toggle('d-none', !show);
  const textEl = $('loadingText');
  if (textEl) textEl.textContent = text;
}

function showDownloadOverlay(show) {
  const overlay = $('downloadOverlay');
  if (!overlay) return;
  overlay.classList.toggle('d-none', !show);

  if (show) {
    // Clone to wipe any previous listener, then attach fresh one
    const cancelBtn = $('cancelDownloadBtn');
    if (cancelBtn) {
      const freshBtn = cancelBtn.cloneNode(true);
      cancelBtn.replaceWith(freshBtn);
      freshBtn.addEventListener('click', cancelDownload);
    }
  }
}

function setDownloadStatusText(text) {
  const el = $('downloadStatusText');
  if (el) el.textContent = text;
}

function setFetchBtnLoading(loading) {
  const btn     = $('fetchBtn');
  const text    = $('fetchBtnText');
  const spinner = $('fetchSpinner');
  if (!btn) return;

  btn.disabled = loading;
  if (text)    text.textContent = loading ? 'Fetching...' : 'Fetch Video';
  if (spinner) spinner.classList.toggle('d-none', !loading);
}

function showResultsSection(show) {
  const section = $('resultsSection');
  if (!section) return;
  section.classList.toggle('d-none', !show);
}

/* ============================================================
   VALIDATION HELPER
============================================================ */
function isValidYouTubeUrl(url) {
  return /^https?:\/\/(www\.)?(youtube\.com\/watch\?.*v=[\w-]+|youtu\.be\/[\w-]+|youtube\.com\/shorts\/[\w-]+|youtube\.com\/embed\/[\w-]+|m\.youtube\.com\/watch\?.*v=[\w-]+)/.test(url);
}

/* ============================================================
   SANITISE HTML (prevent XSS in dynamic content)
============================================================ */
function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}
