# Vimeo → YouTube Uploader

A desktop GUI tool that downloads Vimeo videos and uploads them to YouTube as unlisted videos, automatically adding them to a **My Private Collection** playlist.

## Features

- Paste one or more Vimeo URLs into a queue
- Auto-fetches video title via yt-dlp (editable before upload)
- Downloads at selectable quality (240p → 1080p)
- Uploads to YouTube as **Unlisted** via OAuth 2.0
- Adds every video to a shared **My Private Collection** playlist
- Cookie support for member-only / embedded Vimeo videos
- Dark mode UI built with PyQt5

## Requirements

- Python 3.8+
- ffmpeg on PATH ([ffmpeg.org](https://ffmpeg.org/download.html))
- A Google Cloud project with YouTube Data API v3 enabled (see Setup)

## Installation

```bash
pip install PyQt5 requests yt-dlp
```

## Setup

### Step 1 — Get your Google credentials (one time)

1. Go to [console.cloud.google.com](https://console.cloud.google.com)
2. Create a project (e.g. `vimeo-grab`)
3. Go to **APIs & Services → Library**, search for and enable **YouTube Data API v3**
4. Go to **APIs & Services → Credentials**
5. Click **Create Credentials → OAuth 2.0 Client ID**
6. Application type: **Desktop app**
7. Click **Download JSON** — this is your `client_secret.json`

> `client_secret.json` is gitignored and never committed. Keep it local.

### Step 2 — Load credentials in the app

Run the app and click **📂 Load client_secret.json** in the Setup panel.
Click the **?** button for a step-by-step guide inside the app.

### Step 3 — Authorise your YouTube account

Click **🔑 Authorise YouTube** — your browser opens, log in with your Google account, then close the tab. The token is saved to `~/.vimeo_yt_token.json` permanently.

### Step 4 — Cookies (optional)

Required for member-only or embedded Vimeo videos. Export from your browser using the **"Get cookies.txt LOCALLY"** extension, then click **📂 Browse…** in the Cookies panel.

## Usage

1. Paste a Vimeo URL into the input field → press **Enter** or **Add**
2. Title auto-populates within a few seconds (double-click to edit)
3. Select quality from the dropdown
4. Click **▶ Start**

The resulting YouTube URL appears in the Results panel. All videos are added to the **My Private Collection** playlist automatically.

## Files

| File | Purpose |
|------|---------|
| `vimeo_uploader.py` | Main application |
| `client_secret.json` | Your Google OAuth credentials — **not committed, keep local** |
| `PROMPT.md` | AI development prompt for Claude |
| `requirements.txt` | Python dependencies |
| `.gitignore` | Excludes secrets, tokens, cookies |

## Notes

- Videos are uploaded as **Unlisted** — only people with the link can watch
- The YouTube free tier allows ~100 uploads/day
- Playlist ID is cached in `~/.vimeo_yt_playlist.json` after first upload
- Delete `~/.vimeo_yt_token.json` to re-authorise with a different Google account
