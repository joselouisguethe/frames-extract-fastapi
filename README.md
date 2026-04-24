# Frames Extract (FastAPI)

A small **FastAPI** service that downloads remote **video** and **audio** files, inspects them with **FFmpeg/FFprobe**, and either **extracts evenly spaced JPEG frames** or **returns audio duration**. Extracted frames are saved on disk and exposed over HTTP as static files.

---

## What it does

| Endpoint | Purpose |
|----------|---------|
| `GET /` | Short help message with the main URLs to call |
| `GET /extract-frames` | Download an MP4 from a URL, sample frames, save JPGs, return public URLs |
| `GET /audio-duration` | Download audio from a URL, probe it, return duration in seconds and a simple time string |

Interactive API docs are available when the app is running:

- **Swagger UI:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **ReDoc:** [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

The message at `GET /` may mention a file-upload endpoint for audio; the routes actually registered in `main.py` are the three in the table above—use `/docs` to see the live list.

---

## Requirements

- **Python 3** (version your environment normally uses for FastAPI)
- **FFmpeg** (including `ffprobe`) installed and available on your `PATH` — the app shells out via the `ffmpeg-python` package

Python dependencies are listed in `requirements.txt`:

- `fastapi`, `uvicorn` — web server
- `requests` — download remote files
- `ffmpeg-python` — probe and transcode

---

## Install and run

From the project directory:

```bash
python -m venv .venv
```

Activate the virtual environment (Windows PowerShell):

```powershell
.\.venv\Scripts\Activate.ps1
```

Install packages:

```bash
pip install -r requirements.txt
```

Start the server (example with auto-reload for development):

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Then open `http://127.0.0.1:8000` in a browser or call the endpoints below.

---

## Configuration (in code)

These values live at the top of `main.py` and control frame extraction and how frame URLs are built:

| Constant | Default | Meaning |
|----------|---------|---------|
| `START_TIME` | `1` | First frame is taken at this many seconds into the video |
| `INTERVAL` | `3` | Seconds between subsequent frames |
| `DESIRED_NUM_FRAMES` | `10` | Maximum number of frames (capped by video length) |
| `SERVER_IP` | `http://104.248.223.107` | Base URL prepended to each frame path in the JSON response |

**Frames on disk:** JPGs are written under a `frames/` folder next to `main.py`, grouped by date (`YYYY-MM-DD`). The app mounts that folder at **`/frames`**, so each returned URL looks like:

`{SERVER_IP}/frames/{date}/{filename}.jpg`

Adjust `SERVER_IP` to match wherever you deploy (for example your public hostname or `http://127.0.0.1:8000` during local testing).

---

## API usage (quick examples)

**Extract frames** — pass a direct link to an MP4. The server checks that the response `Content-Type` looks like a video.

```http
GET /extract-frames?video_url=https://example.com/video.mp4
```

Example JSON shape (paths depend on your config):

```json
{
  "video_url": "...",
  "video_duration": 120.5,
  "frames_extracted": 10,
  "frames": ["http://your-server/frames/2026-04-23/video_01.jpg", "..."],
  "folder": "C:\\...\\frames\\2026-04-23"
}
```

**Audio duration** — pass a direct URL to an audio file (mp3, wav, etc.):

```http
GET /audio-duration?audio_url=https://example.com/track.mp3
```

The handler tries to reject obvious non-audio payloads (empty files, JSON/HTML-looking data) before calling ffprobe.

---

## Behavior notes

- **Temporary files:** Downloaded video/audio are written to temp files and deleted after each request (important on Windows: file handles are closed properly before FFmpeg runs).
- **Errors:** Many failures return `400` with a JSON `error` message (bad URL, wrong content type, unreadable media, video too short for the configured start time, etc.).
- **Static files:** Do not expose `/frames` on the public internet unless that matches your security model; it serves whatever JPGs the extractor has written.

---

## Project layout

```
frames-extract-fastapi/
├── main.py           # FastAPI app, routes, and settings
├── requirements.txt  # Python dependencies
├── frames/           # Created at runtime; extracted JPGs (gitignored if you add that)
└── README.md
```

---

## License

Not specified in this repository; add a `LICENSE` file if you need one for distribution.
