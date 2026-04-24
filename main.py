from fastapi import FastAPI, Query, File, UploadFile
from fastapi.responses import JSONResponse
import os
import math
from datetime import datetime
import tempfile
import requests
import ffmpeg
import shutil
from fastapi.staticfiles import StaticFiles

# Settings
START_TIME = 1
INTERVAL = 3
DESIRED_NUM_FRAMES = 10
SERVER_IP = "http://104.248.123.107"

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
FRAME_FOLDER = os.path.join(BASE_DIR, "frames")
os.makedirs(FRAME_FOLDER, exist_ok=True)

app = FastAPI()
app.mount("/frames", StaticFiles(directory=FRAME_FOLDER), name="frames")

# ====================================================
# HELPERS
# ====================================================
def seconds_to_hms(seconds: float) -> str:
    """Convert seconds (float) to HH:MM:SS.mmm"""
    total_ms = int(seconds * 1000)
    s = (total_ms // 1000) % 60
    m = (total_ms // 60000) % 60
    h = total_ms // 3600000
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    else:
        return f"{m:02d}:{s:02d}"

# ====================================================
# ROUTES
# ====================================================
@app.get("/")
async def welcome():
    return {
        "message": (
            "Use /extract-frames?video_url=VIDEO_URL "
            "or /audio-duration?audio_url=AUDIO_URL "
            "or POST /audio-duration/file with an uploaded file."
        )
    }

# -------------------------------
# EXISTING: VIDEO FRAME EXTRACTOR
# -------------------------------
@app.get("/extract-frames")
async def extract_frames(video_url: str = Query(..., description="URL of the MP4 video")):
    temp_video_path = None

    try:
        # -------------------------
        # STEP 1 — DOWNLOAD VIDEO
        # -------------------------
        headers = {"User-Agent": "Mozilla/5.0"}
        response = requests.get(video_url, stream=True, timeout=60, headers=headers)
        response.raise_for_status()

        # Prevent decoding HTML files
        content_type = response.headers.get("Content-Type", "")
        if "video" not in content_type:
            return JSONResponse(
                {"error": f"URL is not a video (Content-Type: {content_type})"},
                status_code=400
            )

        # Save to temp file
        fd, temp_video_path = tempfile.mkstemp(suffix=".mp4")
        os.close(fd)  # VERY IMPORTANT ON WINDOWS

        with open(temp_video_path, "wb") as tmp_file:
            shutil.copyfileobj(response.raw, tmp_file)

        if os.path.getsize(temp_video_path) == 0:
            return JSONResponse({"error": "Downloaded file is empty"}, status_code=400)

        print(f"Downloaded to: {temp_video_path}")

        # -------------------------
        # STEP 2 — FFPROBE
        # -------------------------
        try:
            probe = ffmpeg.probe(temp_video_path)
        except ffmpeg.Error as e:
            return JSONResponse(
                {"error": f"FFprobe failed. Video unreadable.\n{e.stderr.decode()}"},
                status_code=400
            )

        video_duration = float(probe["format"]["duration"])
        print(f"Duration: {video_duration}s")

        # -------------------------
        # STEP 3 — TIMESTAMPS
        # -------------------------
        max_frames = math.floor((video_duration - START_TIME) / INTERVAL) + 1
        num_frames = min(DESIRED_NUM_FRAMES, max_frames)

        if num_frames <= 0:
            return JSONResponse(
                {"error": f"Video too short to extract frames from {START_TIME}s"},
                status_code=400
            )

        timestamps = [START_TIME + i * INTERVAL for i in range(num_frames)]

        # -------------------------
        # STEP 4 — OUTPUT FOLDER
        # -------------------------
        date_folder = datetime.now().strftime("%Y-%m-%d")
        output_folder = os.path.join(FRAME_FOLDER, date_folder)
        os.makedirs(output_folder, exist_ok=True)

        # Base name for frames
        base_name = os.path.basename(video_url).split("?")[0]
        base_name = os.path.splitext(base_name)[0] or "frame"

        # -------------------------
        # STEP 5 — EXTRACT FRAMES
        # -------------------------
        extracted_frames = []

        for idx, ts in enumerate(timestamps, start=1):
            output_file = os.path.join(output_folder, f"{base_name}_{idx:02d}.jpg")

            try:
                (
                    ffmpeg
                    .input(temp_video_path, ss=ts)
                    .output(output_file, vframes=1, q=2)
                    .overwrite_output()
                    .run(capture_stdout=True, capture_stderr=True)
                )
                extracted_frames.append(output_file)
            except ffmpeg.Error as e:
                print(f"FFmpeg failed at {ts}s:\n{e.stderr.decode()}")

        public_frames = [
            f"{SERVER_IP}/frames/{date_folder}/{os.path.basename(frame)}"
            for frame in extracted_frames
        ]

        return {
            "video_url": video_url,
            "video_duration": video_duration,
            "frames_extracted": len(extracted_frames),
            "frames": public_frames,
            "folder": output_folder,
        }

    except Exception as e:
        return JSONResponse({"error": f"Server error: {str(e)}"}, status_code=500)

    finally:
        if temp_video_path and os.path.exists(temp_video_path):
            os.remove(temp_video_path)


@app.get("/audio-duration")
async def audio_duration(
    audio_url: str = Query(..., description="Direct URL of the audio file (mp3/wav/etc)")
):
    temp_audio_path = None

    try:
        # 1. Download file
        headers = {"User-Agent": "Mozilla/5.0"}
        with requests.get(audio_url, stream=True, timeout=60, headers=headers) as resp:
            resp.raise_for_status()
            content_type = resp.headers.get("Content-Type", "")

            url_path = audio_url.split("?")[0]
            _, ext = os.path.splitext(url_path)
            ext = ext or ".audio"

            fd, temp_audio_path = tempfile.mkstemp(suffix=ext)
            os.close(fd)

            with open(temp_audio_path, "wb") as f:
                shutil.copyfileobj(resp.raw, f)

        size_bytes = os.path.getsize(temp_audio_path)
        if size_bytes == 0:
            return JSONResponse(
                {"error": "Downloaded file is empty (0 bytes)", "audio_url": audio_url},
                status_code=400,
            )

        # 2. Inspect first bytes to catch text/JSON/HTML
        with open(temp_audio_path, "rb") as f:
            head = f.read(64)

        # Quick heuristic
        if head.startswith(b"{") or head.startswith(b"<") or head.startswith(b"["):
            return JSONResponse(
                {
                    "error": "Downloaded data looks like text/JSON/HTML, not raw audio. "
                             "The URL is not pointing to an actual audio file.",
                    "audio_url": audio_url,
                    "content_type": content_type,
                    "downloaded_size_bytes": size_bytes,
                    "first_bytes_text": head.decode(errors="replace"),
                },
                status_code=400,
            )

        # 3. ffprobe
        try:
            probe = ffmpeg.probe(temp_audio_path)
        except ffmpeg.Error as e:
            return JSONResponse(
                {
                    "error": "FFprobe failed. Audio unreadable.",
                    "audio_url": audio_url,
                    "content_type": content_type,
                    "downloaded_size_bytes": size_bytes,
                    "ffprobe_stderr": e.stderr.decode(errors="replace"),
                },
                status_code=400,
            )

        # 4. Extract duration
        duration = None
        if "format" in probe and "duration" in probe["format"]:
            duration = float(probe["format"]["duration"])
        else:
            for stream in probe.get("streams", []):
                if stream.get("codec_type") == "audio" and "duration" in stream:
                    duration = float(stream["duration"])
                    break

        if duration is None:
            return JSONResponse(
                {
                    "error": "Could not determine audio duration from ffprobe output",
                    "audio_url": audio_url,
                    "content_type": content_type,
                    "downloaded_size_bytes": size_bytes,
                },
                status_code=400,
            )

        return {
            "audio_url": audio_url,
            "audio_duration_seconds": int(duration),
            "audio_duration_human": seconds_to_hms(int(duration)),
            "content_type": content_type,
            "downloaded_size_bytes": size_bytes,
        }

    except Exception as e:
        return JSONResponse(
            {"error": f"Server error: {str(e)}", "audio_url": audio_url},
            status_code=500,
        )

    finally:
        if temp_audio_path and os.path.exists(temp_audio_path):
            os.remove(temp_audio_path)
