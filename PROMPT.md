# AI Development Prompt — Vimeo → YouTube Uploader

## Project overview

A single-file Python/PyQt5 desktop GUI (`vimeo_uploader.py`) that:
1. Accepts a queue of Vimeo URLs (with optional cookies for member-only content)
2. Downloads each video via yt-dlp at user-selected quality
3. Uploads each video to YouTube as Unlisted via the YouTube Data API v3
4. Adds each uploaded video to a YouTube playlist called **My Private Collection**
5. Displays the resulting YouTube URL in a results panel

## Architecture

**Single file** — everything lives in `vimeo_uploader.py`. No packages, no build step.

**Credentials** — OAuth credentials are loaded from `client_secret.json` (next to the script, gitignored). The app has a **📂 Load client_secret.json** button and a **?** help dialog explaining where to get it.

**Threading model:**
- `TitleFetchThread` — background yt-dlp `--print title` call, fires per URL added to queue
- `WorkerThread` — download → upload pipeline, one video at a time
- `AuthThread` — OAuth browser flow

**Auth flow:**
- `client_secret.json` loaded via `load_client_config()` at auth time
- Token saved to `~/.vimeo_yt_token.json`
- Playlist ID cached to `~/.vimeo_yt_playlist.json`

**UI layout:** Two-column PyQt5 window (fixed 900×700px)
- Left: Setup panel (Step 1: load JSON, Step 2: authorise YouTube), cookie picker, info panel
- Right: URL queue (QTableWidget, 2 cols: URL + editable Title), buttons, progress, log, results

## Key constants

```python
PLAYLIST_NAME    = "My Private Collection"
CLIENT_SECRET_FILE = Path(__file__).parent / "client_secret.json"
TOKEN_FILE       = Path.home() / ".vimeo_yt_token.json"
PLAYLIST_ID_FILE = Path.home() / ".vimeo_yt_playlist.json"
CONFIG_FILE      = Path.home() / ".vimeo_uploader_config.json"
```

## Colour palette

```python
DARK_BG      = "#1e1e2e"
DARK_SURFACE = "#2a2a3d"
DARK_BORDER  = "#3d3d55"
ACCENT       = "#7c6af7"
TEXT_PRIMARY = "#cdd6f4"
TEXT_MUTED   = "#6c7086"
SUCCESS      = "#a6e3a1"
WARNING      = "#f9e2af"
ERROR        = "#f38ba8"
```

## Developer conventions

- **No re-encoding** — videos uploaded raw; YouTube handles transcoding
- **No URL shortener** — `https://youtu.be/{id}` is short enough
- **Title is editable** — double-click the Title column before starting
- **URL stripping** — paste input strips hyperlink/markdown formatting, extracts plain URL
- **Delete key** removes selected rows from the queue table
- **Clear button** resets queue, log, results, progress in one click
- **Cookie path** saved to config JSON, displayed with green tick when loaded
- **client_secret.json** is gitignored — users load it via the in-app browse button

## YouTube upload flow

1. `POST /upload/youtube/v3/videos?uploadType=resumable` — initiate session
2. `PUT {Location}` in 4 MB chunks — streaming upload with progress
3. On 200/201, extract `id` → `https://youtu.be/{id}`
4. `GET /youtube/v3/playlists` (or create) → get/cache playlist ID
5. `POST /youtube/v3/playlistItems` — add video to playlist

## OAuth scopes required

```python
["https://www.googleapis.com/auth/youtube.upload",
 "https://www.googleapis.com/auth/youtube"]
```

## Common tasks for Claude

**Add a feature:** Read `vimeo_uploader.py` fully first. Keep single-file architecture.

**Fix layout issues:** Window is `setFixedSize(900, 700)`. All dynamic elements have `setFixedHeight()`. Adjust those values — don't remove them.

**Change playlist name:** Update `PLAYLIST_NAME` and delete `~/.vimeo_yt_playlist.json`.

**Update credentials:** User loads new `client_secret.json` via the in-app button. Never bake credentials into the script.
