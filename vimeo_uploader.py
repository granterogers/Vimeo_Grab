import sys
import os
import re
import json
import time
import base64
import subprocess
import tempfile
import shutil
import requests
import threading
from pathlib import Path
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QTextEdit, QProgressBar,
    QGroupBox, QFormLayout, QFrame, QComboBox,
    QListWidget, QListWidgetItem, QFileDialog, QSystemTrayIcon
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt5.QtGui import QFont, QTextCursor

# ─── GOOGLE OAUTH CREDENTIALS (loaded from file) ───────────────────────────────
# Place your downloaded client_secret.json next to this script.
# Get it from: console.cloud.google.com → APIs & Services → Credentials → OAuth 2.0 Client IDs
CLIENT_SECRET_FILE = Path(__file__).parent / "client_secret.json"

def load_client_config():
    if CLIENT_SECRET_FILE.exists():
        try:
            return json.loads(CLIENT_SECRET_FILE.read_text())
        except Exception as e:
            raise RuntimeError(f"Could not read client_secret.json: {e}")
    raise RuntimeError(
        "client_secret.json not found.\n\n"
        "Download it from console.cloud.google.com → APIs & Services → "
        "Credentials → your OAuth 2.0 Client ID → Download JSON.\n\n"
        f"Place it next to vimeo_uploader.py:\n{CLIENT_SECRET_FILE}"
    )

CLIENT_CONFIG = None  # Loaded lazily on first auth call

TOKEN_FILE   = Path.home() / ".vimeo_yt_token.json"
SCOPES       = ["https://www.googleapis.com/auth/youtube.upload",
                "https://www.googleapis.com/auth/youtube"]
YOUTUBE_UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"

# ─── CONFIG ────────────────────────────────────────────────────────────────────
CONFIG_FILE = Path.home() / ".vimeo_uploader_config.json"
DEFAULT_CONFIG = {
    "cookies_path": str(Path.home() / "Downloads" / "cookies.txt"),
}

# Quality options
QUALITY_OPTIONS = {
    "240p":          "bestvideo[height<=240]+bestaudio/best[height<=240]/best",
    "360p":          "bestvideo[height<=360]+bestaudio/best[height<=360]/best",
    "540p":          "bestvideo[height<=540]+bestaudio/best[height<=540]/best",
    "720p":          "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
    "1080p":         "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
    "Best available":"bestvideo+bestaudio/best",
}
DEFAULT_QUALITY = "720p"


# ─── PALETTE ───────────────────────────────────────────────────────────────────
DARK_BG      = "#1e1e2e"
DARK_SURFACE = "#2a2a3d"
DARK_BORDER  = "#3d3d55"
ACCENT       = "#7c6af7"
ACCENT_HOVER = "#9580ff"
TEXT_PRIMARY = "#cdd6f4"
TEXT_MUTED   = "#6c7086"
SUCCESS      = "#a6e3a1"
WARNING      = "#f9e2af"
ERROR        = "#f38ba8"

QSS = f"""
QMainWindow, QWidget {{
    background-color: {DARK_BG};
    color: {TEXT_PRIMARY};
    font-family: 'Segoe UI', sans-serif;
    font-size: 13px;
}}
QGroupBox {{
    border: 1px solid {DARK_BORDER};
    border-radius: 6px;
    margin-top: 10px;
    padding: 8px;
    font-weight: bold;
    color: {TEXT_MUTED};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
}}
QLineEdit, QComboBox {{
    background-color: {DARK_SURFACE};
    border: 1px solid {DARK_BORDER};
    border-radius: 4px;
    padding: 5px 8px;
    color: {TEXT_PRIMARY};
}}
QLineEdit:focus, QComboBox:focus {{ border: 1px solid {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{
    background-color: {DARK_SURFACE};
    border: 1px solid {DARK_BORDER};
    color: {TEXT_PRIMARY};
    selection-background-color: {ACCENT};
}}
QPushButton {{
    background-color: {ACCENT};
    color: white;
    border: none;
    border-radius: 4px;
    padding: 7px 18px;
    font-weight: bold;
}}
QPushButton:hover {{ background-color: {ACCENT_HOVER}; }}
QPushButton:disabled {{ background-color: {DARK_BORDER}; color: {TEXT_MUTED}; }}
QPushButton#secondary {{
    background-color: {DARK_SURFACE};
    color: {TEXT_PRIMARY};
    border: 1px solid {DARK_BORDER};
}}
QPushButton#secondary:hover {{ border: 1px solid {ACCENT}; color: {ACCENT}; }}
QProgressBar {{
    background-color: {DARK_SURFACE};
    border: 1px solid {DARK_BORDER};
    border-radius: 4px;
    height: 8px;
    color: transparent;
}}
QProgressBar::chunk {{ background-color: {ACCENT}; border-radius: 4px; }}
QTextEdit {{
    background-color: {DARK_SURFACE};
    border: 1px solid {DARK_BORDER};
    border-radius: 4px;
    color: {TEXT_PRIMARY};
    font-family: 'Consolas', monospace;
    font-size: 11px;
    padding: 4px;
}}
QTabWidget::pane {{ border: 1px solid {DARK_BORDER}; border-radius: 4px; }}
QTabBar::tab {{
    background: {DARK_SURFACE}; color: {TEXT_MUTED};
    padding: 5px 14px; border: 1px solid {DARK_BORDER};
    border-bottom: none; border-radius: 4px 4px 0 0;
}}
QTabBar::tab:selected {{ background: {DARK_BG}; color: {TEXT_PRIMARY}; border-bottom: 1px solid {DARK_BG}; }}
QTabBar::tab:hover {{ color: {ACCENT}; }}
QFrame#divider {{ background-color: {DARK_BORDER}; max-height: 1px; }}
QLabel#muted {{ color: {TEXT_MUTED}; font-size: 11px; }}
"""

# ─── YOUTUBE AUTH HELPERS ──────────────────────────────────────────────────────
def get_credentials():
    """Load saved token or return None if not yet authorised."""
    if TOKEN_FILE.exists():
        try:
            data = json.loads(TOKEN_FILE.read_text())
            return data
        except: pass
    return None

def save_token(token_data):
    TOKEN_FILE.write_text(json.dumps(token_data))

def refresh_access_token(token_data):
    """Refresh the access token using the refresh token."""
    cfg = load_client_config()
    resp = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id":     cfg["installed"]["client_id"],
        "client_secret": cfg["installed"]["client_secret"],
        "refresh_token": token_data["refresh_token"],
        "grant_type":    "refresh_token",
    })
    if resp.status_code == 200:
        new = resp.json()
        token_data["access_token"] = new["access_token"]
        token_data["expires_in"]   = new.get("expires_in", 3600)
        token_data["obtained_at"]  = time.time()
        save_token(token_data)
        return token_data
    raise RuntimeError(f"Token refresh failed: {resp.text}")

def get_valid_access_token():
    """Get a valid access token, refreshing if needed."""
    creds = get_credentials()
    if not creds:
        raise RuntimeError("NOT_AUTHORISED")
    # Refresh if expired or within 60s of expiry
    obtained = creds.get("obtained_at", 0)
    expires  = creds.get("expires_in", 3600)
    if time.time() > obtained + expires - 60:
        creds = refresh_access_token(creds)
    return creds["access_token"]

def do_oauth_flow(log_cb):
    """Run the OAuth device/localhost flow and save token."""
    import urllib.parse, urllib.request, http.server, webbrowser

    cfg           = load_client_config()
    client_id     = cfg["installed"]["client_id"]
    client_secret = cfg["installed"]["client_secret"]
    redirect_uri  = "http://localhost:8765"
    scope         = " ".join(SCOPES)

    auth_url = (
        "https://accounts.google.com/o/oauth2/auth"
        f"?client_id={urllib.parse.quote(client_id)}"
        f"&redirect_uri={urllib.parse.quote(redirect_uri)}"
        f"&response_type=code"
        f"&scope={urllib.parse.quote(scope)}"
        f"&access_type=offline"
        f"&prompt=consent"
    )

    code_holder = [None]

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query)
            if "code" in params:
                code_holder[0] = params["code"][0]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<h2>Authorised! You can close this tab.</h2>")
        def log_message(self, *args): pass

    server = http.server.HTTPServer(("localhost", 8765), Handler)
    server.timeout = 120

    log_cb("🌐 Opening browser for YouTube authorisation…")
    webbrowser.open(auth_url)

    server.handle_request()

    if not code_holder[0]:
        raise RuntimeError("OAuth cancelled or timed out.")

    # Exchange code for tokens
    resp = requests.post("https://oauth2.googleapis.com/token", data={
        "code":          code_holder[0],
        "client_id":     client_id,
        "client_secret": client_secret,
        "redirect_uri":  redirect_uri,
        "grant_type":    "authorization_code",
    })
    if resp.status_code != 200:
        raise RuntimeError(f"Token exchange failed: {resp.text}")

    token_data = resp.json()
    token_data["obtained_at"] = time.time()
    save_token(token_data)
    log_cb("✅ YouTube account authorised and token saved.")
    return token_data

# ─── DEBUG BLOB PARSER ────────────────────────────────────────────────────────
def parse_debug_blob(blob_text):
    """
    Parse a Vimeo base64 telemetry blob and extract clip ID.
    Returns (vimeo_url, None) on success or raises ValueError.
    """
    blob_text = blob_text.strip()
    # Add padding if needed
    padding = 4 - len(blob_text) % 4
    if padding != 4:
        blob_text += "=" * padding
    try:
        decoded = base64.b64decode(blob_text).decode("utf-8", errors="replace")
    except Exception as e:
        raise ValueError(f"Could not decode blob: {e}")

    # Try to parse as JSON
    try:
        data = json.loads(decoded)
    except Exception:
        raise ValueError("Decoded blob is not valid JSON.")

    # Look for clipId in known locations
    clip_id = None
    if "tpl" in data:
        clip_id = data["tpl"].get("clipId")
    if not clip_id:
        clip_id = data.get("clipId")
    if not clip_id:
        # Search recursively
        def find_clip_id(obj):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if k in ("clipId", "clip_id") and isinstance(v, int):
                        return v
                    result = find_clip_id(v)
                    if result: return result
            elif isinstance(obj, list):
                for item in obj:
                    result = find_clip_id(item)
                    if result: return result
            return None
        clip_id = find_clip_id(data)

    if not clip_id:
        raise ValueError("Could not find clip ID in debug blob.")

    return f"https://vimeo.com/{clip_id}"



PLAYLIST_NAME = "My Private Collection"
PLAYLIST_ID_FILE = Path.home() / ".vimeo_yt_playlist.json"

def get_or_create_playlist(access_token, log_cb):
    """Return playlist ID, creating it if it doesn't exist yet."""
    # Check cached ID first
    if PLAYLIST_ID_FILE.exists():
        try:
            data = json.loads(PLAYLIST_ID_FILE.read_text())
            pid  = data.get("playlist_id")
            if pid:
                log_cb(f"📋 Using playlist: {PLAYLIST_NAME}")
                return pid
        except: pass

    log_cb(f"📋 Creating playlist '{PLAYLIST_NAME}'…")
    resp = requests.post(
        "https://www.googleapis.com/youtube/v3/playlists?part=snippet,status",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type":  "application/json",
        },
        data=json.dumps({
            "snippet": {
                "title":       PLAYLIST_NAME,
                "description": "Videos downloaded from Vimeo",
            },
            "status": {"privacyStatus": "unlisted"},
        }),
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"Failed to create playlist: {resp.text[:200]}")

    playlist_id = resp.json()["id"]
    PLAYLIST_ID_FILE.write_text(json.dumps({"playlist_id": playlist_id}))
    log_cb(f"✅ Playlist created.")
    return playlist_id

def add_to_playlist(access_token, playlist_id, video_id, log_cb):
    """Add a video to the playlist."""
    resp = requests.post(
        "https://www.googleapis.com/youtube/v3/playlistItems?part=snippet",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type":  "application/json",
        },
        data=json.dumps({
            "snippet": {
                "playlistId": playlist_id,
                "resourceId": {
                    "kind":    "youtube#video",
                    "videoId": video_id,
                },
            }
        }),
    )
    if resp.status_code not in (200, 201):
        log_cb(f"⚠ Could not add to playlist: {resp.text[:100]}")
    else:
        log_cb(f"✅ Added to playlist '{PLAYLIST_NAME}'.")


class AuthThread(QThread):
    log      = pyqtSignal(str)
    finished = pyqtSignal()
    error    = pyqtSignal(str)

    def run(self):
        try:
            do_oauth_flow(self.log.emit)
            self.finished.emit()
        except Exception as e:
            self.error.emit(str(e))

# ─── TITLE FETCH THREAD ────────────────────────────────────────────────────────
class TitleFetchThread(QThread):
    done = pyqtSignal(int, str)

    def __init__(self, row, url, cookies_path):
        super().__init__()
        self.row          = row
        self.url          = url
        self.cookies_path = cookies_path

    def run(self):
        try:
            cmd = [sys.executable, "-m", "yt_dlp",
                   "--print", "title", "--no-download", "--no-playlist"]
            if self.cookies_path and os.path.exists(self.cookies_path):
                cmd += ["--cookies", self.cookies_path]
            cmd.append(self.url)
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            title  = result.stdout.strip().splitlines()[0] if result.stdout.strip() else ""
            if title and result.returncode == 0:
                self.done.emit(self.row, title)
        except Exception:
            pass


# ─── WORKER THREAD ─────────────────────────────────────────────────────────────
class WorkerThread(QThread):
    log      = pyqtSignal(str)
    progress = pyqtSignal(int, str)
    eta      = pyqtSignal(str)
    finished = pyqtSignal(str)
    error    = pyqtSignal(str)

    def __init__(self, page_url, title, quality_fmt, cookies_path):
        super().__init__()
        self.page_url     = page_url
        self.title        = title
        self.quality_fmt  = quality_fmt
        self.cookies_path = cookies_path
        self._stopped     = False

    def stop(self): self._stopped = True

    def run(self):
        tmpdir = tempfile.mkdtemp(prefix="vimeo_up_")
        try:
            video_path = self._download(tmpdir)
            if self._stopped: return
            yt_url = self._upload_youtube(video_path)
            if self._stopped: return
            self.finished.emit(yt_url)
        except Exception as e:
            self.error.emit(str(e))
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
            self.log.emit("🧹 Temp files cleaned up.")

    def _download(self, tmpdir):
        self.progress.emit(0, "Downloading…")
        self.log.emit("▶ Starting yt-dlp download…")
        # Brief pause to avoid rate-limiting after format scan
        time.sleep(3)

        # Support "vimeo_url | referer_url" format
        if "|" in self.page_url:
            parts     = self.page_url.split("|", 1)
            video_url = parts[0].strip()
            referer   = parts[1].strip()
        else:
            video_url = self.page_url.strip()
            referer   = None

        out_tmpl = os.path.join(tmpdir, "%(title)s.%(ext)s")
        cmd = [
            sys.executable, "-m", "yt_dlp",
            "-f", self.quality_fmt,
            "--merge-output-format", "mp4",
            "--no-playlist",
            "--sleep-requests", "2",
            "--newline", "-o", out_tmpl,
        ]
        if self.cookies_path and os.path.exists(self.cookies_path):
            cmd += ["--cookies", self.cookies_path]
            self.log.emit(f"🍪 Using cookies: {self.cookies_path}")
        if referer:
            cmd += ["--referer", referer]
            self.log.emit(f"🔗 Referer: {referer}")
        cmd.append(video_url)

        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, bufsize=1)
        last_pct = 0
        for line in proc.stdout:
            line = line.rstrip()
            if not line: continue
            self.log.emit(line)
            m = re.search(r'\[download\]\s+([\d.]+)%.*ETA\s+([\d:]+)', line)
            if m:
                pct = min(int(float(m.group(1))) // 2, 50)
                if pct != last_pct:
                    self.progress.emit(pct, "Downloading…")
                    self.eta.emit(f"ETA {m.group(2)}")
                    last_pct = pct
        proc.wait()
        if proc.returncode != 0:
            raise RuntimeError("yt-dlp failed — check the log.")

        for ext in ("mp4", "mkv", "webm"):
            matches = list(Path(tmpdir).glob(f"*.{ext}"))
            if matches:
                self.log.emit(f"✅ Downloaded: {matches[0].name}")
                self.progress.emit(50, "Download complete")
                self.eta.emit("")
                return str(matches[0])
        raise RuntimeError("Could not find downloaded video file.")

    def _encode(self, input_path, tmpdir):
        self.progress.emit(41, "Re-encoding to H.265…")
        self.log.emit("▶ Re-encoding with ffmpeg (H.265/CRF 28)…")
        out_path   = os.path.join(tmpdir, "encoded.mp4")
        duration   = self._get_duration(input_path)
        start_time = time.time()
        cmd = [
            "ffmpeg", "-y", "-i", input_path,
            "-c:v", "libx265", "-crf", "28", "-preset", "fast",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
            "-progress", "pipe:1", "-nostats", out_path,
        ]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, bufsize=1)
        for line in proc.stdout:
            line = line.strip()
            if line.startswith("out_time_ms="):
                try:
                    out_time = int(line.split("=")[1]) / 1_000_000
                    if duration > 0:
                        frac = min(out_time / duration, 1.0)
                        pct  = 41 + int(frac * 34)
                        elapsed   = time.time() - start_time
                        remaining = (elapsed / frac - elapsed) if frac > 0 else 0
                        self.progress.emit(pct, "Re-encoding…")
                        self.eta.emit(f"ETA {self._fmt_eta(remaining)}")
                except: pass
        proc.wait()
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg failed:\n{proc.stderr.read()[-400:]}")
        size_mb = os.path.getsize(out_path) / 1024 / 1024
        self.log.emit(f"✅ Encoded: {size_mb:.1f} MB")
        self.progress.emit(75, "Encode complete")
        self.eta.emit("")
        return out_path

    def _get_duration(self, path):
        try:
            r = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "json", path], capture_output=True, text=True)
            return float(json.loads(r.stdout)["format"]["duration"])
        except: return 0.0

    def _fmt_eta(self, seconds):
        s = max(0, int(seconds))
        m, s = divmod(s, 60); h, m = divmod(m, 60)
        return f"{h}h {m:02d}m {s:02d}s" if h else (f"{m}m {s:02d}s" if m else f"{s}s")

    def _upload_youtube(self, video_path):
        self.progress.emit(51, "Uploading to YouTube…")
        self.log.emit("▶ Uploading to YouTube (unlisted)…")

        access_token = get_valid_access_token()
        file_size    = os.path.getsize(video_path)

        # 1) Initiate resumable upload
        meta = json.dumps({
            "snippet":  {"title": self.title or "Video", "description": "", "categoryId": "22"},
            "status":   {"privacyStatus": "unlisted"},
        })
        init_resp = requests.post(
            f"{YOUTUBE_UPLOAD_URL}?uploadType=resumable&part=snippet,status",
            headers={
                "Authorization":       f"Bearer {access_token}",
                "Content-Type":        "application/json; charset=UTF-8",
                "X-Upload-Content-Type": "video/mp4",
                "X-Upload-Content-Length": str(file_size),
            },
            data=meta,
        )
        if init_resp.status_code != 200:
            raise RuntimeError(f"YouTube upload init failed: {init_resp.text[:200]}")

        upload_url = init_resp.headers["Location"]
        self.log.emit("✅ Upload session started.")

        # 2) Upload in chunks
        chunk_size  = 4 * 1024 * 1024  # 4 MB
        uploaded    = 0
        start_time  = time.time()
        last_pct    = [51]

        with open(video_path, "rb") as f:
            while uploaded < file_size:
                if self._stopped:
                    return ""
                chunk = f.read(chunk_size)
                end   = uploaded + len(chunk) - 1
                resp  = requests.put(
                    upload_url,
                    headers={
                        "Authorization":  f"Bearer {access_token}",
                        "Content-Range":  f"bytes {uploaded}-{end}/{file_size}",
                        "Content-Length": str(len(chunk)),
                    },
                    data=chunk,
                )
                if resp.status_code not in (200, 201, 308):
                    raise RuntimeError(f"Upload chunk failed {resp.status_code}: {resp.text[:200]}")

                uploaded += len(chunk)
                frac      = uploaded / file_size
                pct       = 51 + int(frac * 44)
                if pct != last_pct[0]:
                    last_pct[0] = pct
                    elapsed   = time.time() - start_time
                    remaining = (elapsed / frac - elapsed) if frac > 0.01 else 0
                    self.progress.emit(pct, "Uploading…")
                    self.eta.emit(f"ETA {self._fmt_eta(remaining)}")

                if resp.status_code in (200, 201):
                    video_id = resp.json()["id"]
                    yt_url   = f"https://youtu.be/{video_id}"
                    self.log.emit(f"✅ Done: {yt_url}")
                    self.progress.emit(95, "Adding to playlist…")
                    # Add to playlist
                    try:
                        playlist_id = get_or_create_playlist(access_token, self.log.emit)
                        add_to_playlist(access_token, playlist_id, video_id, self.log.emit)
                    except Exception as e:
                        self.log.emit(f"⚠ Playlist error: {e}")
                    self.progress.emit(100, "Done!")
                    self.eta.emit("")
                    return yt_url

        raise RuntimeError("Upload completed but no video ID returned.")

# ─── MAIN WINDOW ───────────────────────────────────────────────────────────────
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.config       = self._load_config()
        self.worker       = None
        self._queue       = []
        self._results     = []
        self._auth_thread = None
        self._init_ui()
        self._check_auth_status()

    def _load_config(self):
        if CONFIG_FILE.exists():
            try: return {**DEFAULT_CONFIG, **json.loads(CONFIG_FILE.read_text())}
            except: pass
        return dict(DEFAULT_CONFIG)

    def _save_config(self):
        CONFIG_FILE.write_text(json.dumps(self.config, indent=2))

    def _init_ui(self):
        self.setWindowTitle("Vimeo → YouTube")
        self.setMinimumSize(900, 620)
        self.resize(900, 700)

        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setSpacing(12)
        root.setContentsMargins(16, 16, 16, 16)

        # ── LEFT COLUMN ───────────────────────────────────────────────────────
        left = QVBoxLayout()
        left.setSpacing(10)

        title = QLabel("Vimeo → YouTube")
        title.setFont(QFont("Segoe UI", 15, QFont.Bold))
        title.setStyleSheet(f"color:{ACCENT};")
        sub = QLabel("Download · Upload to YouTube (unlisted)")
        sub.setObjectName("muted")
        left.addWidget(title)
        left.addWidget(sub)

        div = QFrame(); div.setObjectName("divider")
        left.addWidget(div)

        # Auth box
        auth_box    = QGroupBox("Setup")
        auth_layout = QVBoxLayout(auth_box)
        auth_layout.setSpacing(6)

        # Step 1 — client_secret.json
        step1_lbl = QLabel("Step 1 — Google credentials")
        step1_lbl.setStyleSheet(f"color:{TEXT_MUTED}; font-size:11px; font-weight:bold;")
        auth_layout.addWidget(step1_lbl)

        self.json_status = QLabel("❌ client_secret.json not found")
        self.json_status.setWordWrap(True)
        self.json_status.setStyleSheet(f"color:{ERROR}; font-size:11px;")
        auth_layout.addWidget(self.json_status)

        json_btn_row = QHBoxLayout()
        json_browse_btn = QPushButton("📂  Load client_secret.json")
        json_browse_btn.setObjectName("secondary")
        json_browse_btn.clicked.connect(self._browse_client_secret)
        json_how_btn = QPushButton("?")
        json_how_btn.setObjectName("secondary")
        json_how_btn.setFixedWidth(28)
        json_how_btn.setToolTip(
            "How to get client_secret.json:\n"
            "1. Go to console.cloud.google.com\n"
            "2. Create a project (or select existing)\n"
            "3. Enable 'YouTube Data API v3'\n"
            "4. APIs & Services → Credentials\n"
            "5. Create Credentials → OAuth 2.0 Client ID\n"
            "6. Application type: Desktop app\n"
            "7. Click Download JSON\n"
            "8. Load that file here"
        )
        json_how_btn.clicked.connect(self._show_json_help)
        json_btn_row.addWidget(json_browse_btn)
        json_btn_row.addWidget(json_how_btn)
        auth_layout.addLayout(json_btn_row)

        div2 = QFrame(); div2.setObjectName("divider")
        auth_layout.addWidget(div2)

        # Step 2 — YouTube OAuth
        step2_lbl = QLabel("Step 2 — Authorise YouTube account")
        step2_lbl.setStyleSheet(f"color:{TEXT_MUTED}; font-size:11px; font-weight:bold;")
        auth_layout.addWidget(step2_lbl)

        self.auth_status = QLabel("Not authorised")
        self.auth_status.setWordWrap(True)
        self.auth_status.setStyleSheet(f"color:{ERROR}; font-size:11px;")
        auth_layout.addWidget(self.auth_status)

        self.auth_btn = QPushButton("🔑  Authorise YouTube")
        self.auth_btn.clicked.connect(self._do_auth)
        auth_layout.addWidget(self.auth_btn)

        left.addWidget(auth_box)

        # Cookies box
        cookie_box    = QGroupBox("Cookies (optional)")
        cookie_layout = QVBoxLayout(cookie_box)
        cookie_top    = QHBoxLayout()
        self.cookie_tick  = QLabel("✕ No file selected")
        self.cookie_tick.setStyleSheet(f"color:{ERROR}; font-weight:bold;")
        cookie_btn = QPushButton("📂  Browse…")
        cookie_btn.setObjectName("secondary")
        cookie_btn.setFixedWidth(100)
        cookie_btn.clicked.connect(self._browse_cookies)
        cookie_top.addWidget(self.cookie_tick)
        cookie_top.addStretch()
        cookie_top.addWidget(cookie_btn)
        cookie_layout.addLayout(cookie_top)
        self.cookie_path_label = QLabel("")
        self.cookie_path_label.setObjectName("muted")
        self.cookie_path_label.setWordWrap(True)
        cookie_layout.addWidget(self.cookie_path_label)
        left.addWidget(cookie_box)
        # Initialise cookie display
        self._refresh_cookie_display()

        # Info box
        info_box    = QGroupBox("Info")
        info_layout = QVBoxLayout(info_box)
        info_text = QLabel(
            "Videos are uploaded as <b>Unlisted</b> and added to the "
            "<b>My Private Collection</b> playlist automatically.<br><br>"
            "Free · No storage limits · Plays on any device."
        )
        info_text.setWordWrap(True)
        info_text.setObjectName("muted")
        info_layout.addWidget(info_text)
        left.addWidget(info_box)

        left.addStretch()

        # ── RIGHT COLUMN ──────────────────────────────────────────────────────
        right = QVBoxLayout()
        right.setSpacing(10)

        # URL input
        url_box    = QGroupBox("Videos")
        url_layout = QVBoxLayout(url_box)
        url_layout.setSpacing(5)
        url_layout.setContentsMargins(8, 12, 8, 8)

        add_row = QHBoxLayout()
        self.e_url_input = QLineEdit()
        self.e_url_input.setPlaceholderText("Paste Vimeo URL and press Enter or Add…")
        self.e_url_input.setFont(QFont("Consolas", 10))
        self.e_url_input.returnPressed.connect(self._add_url_from_input)
        add_url_btn = QPushButton("Add")
        add_url_btn.setObjectName("secondary")
        add_url_btn.setFixedWidth(50)
        add_url_btn.clicked.connect(self._add_url_from_input)
        add_row.addWidget(self.e_url_input)
        add_row.addWidget(add_url_btn)
        url_layout.addLayout(add_row)

        from PyQt5.QtWidgets import QTableWidget, QTableWidgetItem, QHeaderView
        self.url_table = QTableWidget(0, 2)
        self.url_table.setHorizontalHeaderLabels(["URL", "Title (double-click to edit)"])
        self.url_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.url_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.url_table.verticalHeader().setVisible(False)
        self.url_table.setSelectionBehavior(self.url_table.SelectRows)
        self.url_table.setEditTriggers(self.url_table.DoubleClicked)
        self.url_table.setMinimumHeight(80)
        self.url_table.setFont(QFont("Consolas", 10))
        self.url_table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {DARK_SURFACE};
                border: 1px solid {DARK_BORDER};
                border-radius: 4px;
                color: {TEXT_PRIMARY};
                gridline-color: {DARK_BORDER};
            }}
            QTableWidget::item:selected {{ background-color: {ACCENT}; color: white; }}
            QHeaderView::section {{
                background-color: {DARK_SURFACE};
                color: {TEXT_MUTED};
                border: none;
                border-bottom: 1px solid {DARK_BORDER};
                padding: 3px;
                font-size: 11px;
            }}
        """)
        self.url_table.keyPressEvent = self._url_list_key_press
        url_layout.addWidget(self.url_table)
        from PyQt5.QtWidgets import QSizePolicy
        url_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        right.addWidget(url_box, stretch=1)

        # Buttons + quality on same row
        btn_row = QHBoxLayout()
        self.start_btn  = QPushButton("▶  Start")
        self.cancel_btn = QPushButton("✕  Cancel")
        self.clear_btn  = QPushButton("⬜  Clear")
        self.cancel_btn.setObjectName("secondary")
        self.clear_btn.setObjectName("secondary")
        self.cancel_btn.setEnabled(False)
        self.start_btn.clicked.connect(self._start)
        self.cancel_btn.clicked.connect(self._cancel)
        self.clear_btn.clicked.connect(self._clear_all)
        qual_lbl = QLabel("Quality:")
        qual_lbl.setObjectName("muted")
        self.quality_combo = QComboBox()
        self.quality_combo.setMinimumWidth(120)
        for label in QUALITY_OPTIONS:
            self.quality_combo.addItem(label)
        self.quality_combo.setCurrentText(DEFAULT_QUALITY)
        btn_row.addWidget(self.start_btn)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.clear_btn)
        btn_row.addStretch()
        btn_row.addWidget(qual_lbl)
        btn_row.addWidget(self.quality_combo)
        right.addLayout(btn_row)

        # Progress
        prog_box = QGroupBox("Progress")
        prog_box.setFixedHeight(80)
        prog_layout = QVBoxLayout(prog_box)
        prog_layout.setContentsMargins(8, 14, 8, 8)
        stage_row = QHBoxLayout()
        self.stage_label = QLabel("Idle")
        self.stage_label.setFixedHeight(18)
        self.eta_label = QLabel("")
        self.eta_label.setFixedHeight(18)
        self.eta_label.setObjectName("muted")
        stage_row.addWidget(self.stage_label)
        stage_row.addStretch()
        stage_row.addWidget(self.eta_label)
        prog_layout.addLayout(stage_row)
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(8)
        prog_layout.addWidget(self.progress_bar)
        right.addWidget(prog_box)

        # Log
        log_box = QGroupBox("Log")
        log_layout = QVBoxLayout(log_box)
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFixedHeight(90)
        log_layout.addWidget(self.log_view)
        right.addWidget(log_box)

        # Results list
        results_box = QGroupBox("Results")
        results_layout = QVBoxLayout(results_box)
        self.results_view = QTextEdit()
        self.results_view.setReadOnly(True)
        self.results_view.setFixedHeight(90)
        self.results_view.setFont(QFont("Consolas", 11))
        results_layout.addWidget(self.results_view)
        copy_all_btn = QPushButton("Copy all URLs")
        copy_all_btn.setObjectName("secondary")
        copy_all_btn.setFixedWidth(120)
        copy_all_btn.clicked.connect(self._copy_all)
        results_layout.addWidget(copy_all_btn)
        right.addWidget(results_box)

        root.addLayout(left, 38)
        root.addLayout(right, 62)

    def _browse_client_secret(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select client_secret.json",
            str(Path.home() / "Downloads"),
            "JSON files (*.json);;All files (*)"
        )
        if not path: return
        dest = Path(__file__).parent / "client_secret.json"
        if Path(path).resolve() != dest.resolve():
            import shutil
            shutil.copy(path, dest)
        self._check_auth_status()
        self._log(f"✅ client_secret.json loaded.")

    def _show_json_help(self):
        from PyQt5.QtWidgets import QMessageBox
        msg = QMessageBox(self)
        msg.setWindowTitle("How to get client_secret.json")
        msg.setText(
            "<b>How to get your Google OAuth credentials:</b><br><br>"
            "1. Go to <a href='https://console.cloud.google.com'>console.cloud.google.com</a><br>"
            "2. Create a project (e.g. <i>vimeo-grab</i>)<br>"
            "3. Go to <b>APIs &amp; Services → Library</b><br>"
            "4. Search for and enable <b>YouTube Data API v3</b><br>"
            "5. Go to <b>APIs &amp; Services → Credentials</b><br>"
            "6. Click <b>Create Credentials → OAuth 2.0 Client ID</b><br>"
            "7. Application type: <b>Desktop app</b><br>"
            "8. Click <b>Download JSON</b><br>"
            "9. Load that file using the 📂 button<br><br>"
            "<i>You only need to do this once. The file is stored locally and never uploaded.</i>"
        )
        msg.setTextFormat(Qt.RichText)
        msg.setStyleSheet(f"background-color:{DARK_BG}; color:{TEXT_PRIMARY};")
        msg.exec_()

    def _check_auth_status(self):
        # Step 1 — check client_secret.json
        if CLIENT_SECRET_FILE.exists():
            self.json_status.setText("✔ client_secret.json loaded")
            self.json_status.setStyleSheet(f"color:{SUCCESS}; font-size:11px; font-weight:bold;")
            self.auth_btn.setEnabled(True)
        else:
            self.json_status.setText("❌ client_secret.json not found — load it above first")
            self.json_status.setStyleSheet(f"color:{ERROR}; font-size:11px;")
            self.auth_btn.setEnabled(False)

        # Step 2 — check YouTube token
        creds = get_credentials()
        if creds and creds.get("refresh_token"):
            self.auth_status.setText("✔ YouTube account authorised")
            self.auth_status.setStyleSheet(f"color:{SUCCESS}; font-size:11px; font-weight:bold;")
            self.auth_btn.setText("🔄  Re-authorise")
        else:
            self.auth_status.setText("Not yet authorised — click button below")
            self.auth_status.setStyleSheet(f"color:{TEXT_MUTED}; font-size:11px;")

    def _do_auth(self):
        self.auth_btn.setEnabled(False)
        self.auth_status.setText("Opening browser…")
        self.auth_status.setStyleSheet(f"color:{TEXT_MUTED};")
        self._auth_thread = AuthThread()
        self._auth_thread.log.connect(self._log)
        self._auth_thread.finished.connect(self._on_auth_done)
        self._auth_thread.error.connect(self._on_auth_error)
        self._auth_thread.start()

    def _on_auth_done(self):
        self._check_auth_status()
        self.auth_btn.setEnabled(True)

    def _on_auth_error(self, msg):
        self.auth_status.setText(f"Auth failed: {msg[:60]}")
        self.auth_status.setStyleSheet(f"color:{ERROR};")
        self.auth_btn.setEnabled(True)

    def _refresh_cookie_display(self):
        p = self.config.get("cookies_path", "")
        if p and Path(p).exists():
            self.cookie_tick.setText("✔ Cookies loaded")
            self.cookie_tick.setStyleSheet(f"color:{SUCCESS}; font-size:14px; font-weight:bold;")
            self.cookie_path_label.setText(p)
        else:
            self.cookie_tick.setText("✕ No file selected")
            self.cookie_tick.setStyleSheet(f"color:{ERROR}; font-weight:bold;")
            self.cookie_path_label.setText("")

    def _browse_cookies(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select cookies.txt",
            str(Path.home() / "Downloads"),
            "Text files (*.txt);;All files (*)"
        )
        if path:
            self.config["cookies_path"] = path
            self._save_config()
            self._refresh_cookie_display()
            self._log(f"🍪 Cookies set: {path}")

    def _add_to_url_list(self, url):
        url = url.strip()
        if not url: return
        from PyQt5.QtWidgets import QTableWidgetItem
        from PyQt5.QtGui import QColor
        row = self.url_table.rowCount()
        self.url_table.insertRow(row)
        url_item = QTableWidgetItem(url)
        url_item.setFlags(url_item.flags() & ~0x2)
        self.url_table.setItem(row, 0, url_item)
        title_item = QTableWidgetItem("Fetching title…")
        title_item.setForeground(QColor(TEXT_MUTED))
        self.url_table.setItem(row, 1, title_item)
        cookies = self.config.get("cookies_path", "")
        t = TitleFetchThread(row, url, cookies)
        t.done.connect(self._on_title_fetched)
        t.start()
        if not hasattr(self, '_title_threads'): self._title_threads = []
        self._title_threads.append(t)

    def _on_title_fetched(self, row, title):
        from PyQt5.QtWidgets import QTableWidgetItem
        if row < self.url_table.rowCount():
            self.url_table.setItem(row, 1, QTableWidgetItem(title if title else "Video"))

    def _add_url_from_input(self):
        raw = self.e_url_input.text()
        m   = re.search(r'(https?://[^\s\)\"\']+)', raw)
        url = m.group(1) if m else raw.strip()
        if url:
            self._add_to_url_list(url)
            self.e_url_input.clear()

    def _url_list_key_press(self, event):
        from PyQt5.QtCore import Qt as QtCore
        from PyQt5.QtWidgets import QTableWidget
        if event.key() in (QtCore.Key_Delete, QtCore.Key_Backspace):
            rows = sorted(set(i.row() for i in self.url_table.selectedItems()), reverse=True)
            for row in rows:
                self.url_table.removeRow(row)
        else:
            QTableWidget.keyPressEvent(self.url_table, event)

    def _short_cookie_path(self):
        p = self.config.get("cookies_path", "")
        if not p: return "No file selected"
        return Path(p).name

    def _clear_all(self):
        self.url_table.setRowCount(0)
        self.e_url_input.clear()
        self.log_view.clear()
        self.results_view.clear()
        self.progress_bar.setValue(0)
        self.stage_label.setText("Idle")
        self.eta_label.setText("")
        self._queue   = []
        self._results = []

    def _start(self):
        self._queue = []
        for i in range(self.url_table.rowCount()):
            url_item   = self.url_table.item(i, 0)
            title_item = self.url_table.item(i, 1)
            url   = url_item.text().strip()   if url_item   else ""
            title = title_item.text().strip() if title_item else ""
            if url and title not in ("Fetching…", ""):
                self._queue.append((url, title))
            elif url:
                self._queue.append((url, "Video"))
        if not self._queue:
            self._log("⚠ Enter at least one URL.")
            return
        if not get_credentials():
            self._log("⚠ Authorise YouTube first.")
            return
        self.results_view.clear()
        self.log_view.clear()
        self._results = []
        self.start_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self._process_next()

    def _process_next(self):
        if not self._queue:
            self.stage_label.setText(f"✅ All done — {len(self._results)} uploaded.")
            self._reset_buttons()
            return

        url, title = self._queue.pop(0)
        remaining = len(self._queue)
        quality_fmt = QUALITY_OPTIONS.get(self.quality_combo.currentText(),
                                          "bestvideo+bestaudio/best")
        cookies_path = self.config.get("cookies_path", "")

        self._log(f"\n{'─'*40}")
        self._log(f"▶ Starting: {url}  [{title}]")
        if remaining:
            self._log(f"  ({remaining} more in queue after this)")
        self.stage_label.setText(f"Processing… ({len(self._results)+1} of {len(self._results)+1+remaining})")
        self.progress_bar.setValue(0)

        self.worker = WorkerThread(url, title, quality_fmt, cookies_path)
        self.worker.log.connect(self._log)
        self.worker.progress.connect(self._on_progress)
        self.worker.eta.connect(lambda t: self.eta_label.setText(t))
        self.worker.finished.connect(self._on_done)
        self.worker.error.connect(self._on_error)
        self.worker.start()

    def _cancel(self):
        self._queue = []
        if self.worker:
            self.worker.stop()
            self.worker.terminate()
            self._log("⛔ Cancelled.")
        self._reset_buttons()

    def _reset_buttons(self):
        self.start_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)

    def _log(self, text):
        self.log_view.append(text)
        self.log_view.moveCursor(QTextCursor.End)

    def _on_progress(self, pct, label):
        self.progress_bar.setValue(pct)
        self.stage_label.setText(label)

    def _on_done(self, url):
        self._results.append(url)
        self.results_view.append(url)
        self.results_view.moveCursor(QTextCursor.End)
        self._log(f"✅ Result: {url}")
        self.eta_label.setText("")
        self._process_next()

    def _on_error(self, msg):
        self._log(f"❌ ERROR: {msg}")
        self.eta_label.setText("")
        # Continue with next in queue even after error
        self._process_next()

    def _copy_all(self):
        if self._results:
            QApplication.clipboard().setText("\n".join(self._results))
            self._log("📋 All URLs copied to clipboard.")

# ─── ENTRY POINT ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)

    # System tray icon using built-in Qt icon
    tray = QSystemTrayIcon()
    tray.setIcon(app.style().standardIcon(
        __import__('PyQt5.QtWidgets', fromlist=['QStyle']).QStyle.SP_MediaPlay
    ))
    tray.setToolTip("Vimeo → YouTube Uploader")
    tray.show()

    win = MainWindow()
    win.show()
    sys.exit(app.exec_())
