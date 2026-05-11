# Hayee UK FYP — Audio–Visual Analysis API

FastAPI backend for a mobile-oriented pipeline: upload a short video, sample frames, extract **facial landmarks and embeddings**, extract **MFCC / pitch / spectral** audio features, and return structured JSON. Uploads are written only to a **temporary directory** and are **deleted after each request** (no long-term storage of user media).

## Prerequisites

- **Python 3.10+** and a virtual environment.
- **FFmpeg** on `PATH` for demuxing audio (`ffmpeg -version`). If it is missing, visual analysis still runs; audio is skipped.
- **Default stack is lightweight**: `opencv-python-headless`, NumPy, SciPy, SoundFile (no PyTorch, MediaPipe, or Librosa). Optional ML packages live in `requirements-ml.txt`.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Optional: copy `.env` from your team template and override paths or limits (see **Configuration**).

Run the API:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Interactive docs: `http://localhost:8000/docs`

## Configuration (environment)

| Variable | Default | Purpose |
|----------|---------|---------|
| `MAX_VIDEO_UPLOAD_BYTES` | `52428800` (50 MiB) | Maximum upload size |
| `ALLOWED_VIDEO_EXTENSIONS` | `.mp4`, `.mov`, `.m4v`, `.webm`, `.avi`, `.mkv` | Allowed filename suffixes |
| `MAX_FRAMES_TO_SAMPLE` | `36` | Upper bound on uniformly sampled frames |
| `AUDIO_EXTRACT_SAMPLE_RATE` | `16000` | Target sample rate for decoded mono audio |
| `MFCC_N_COEFF` | `13` | MFCC dimensionality |
| `TEMP_UPLOADS_DIR` | `storage/temp_uploads` | Short-lived upload staging (files removed after analysis) |

All of the above are defined on `app.core.config.Settings` and load from `.env` via `pydantic-settings`.

## API

Base URL: **`/api/v1`** (versioned). The root **`/`** and **`/health`** responses expose app metadata for quick checks.

### `GET /health`

Top-level liveness probe (load balancers, monitoring).

**Response** `200` — JSON:

```json
{
  "status": "ok",
  "service": "Audio Visual Analysis Backend",
  "version": "1.0.0"
}
```

### `GET /api/v1/health`

Same payload as `GET /health`, scoped under the versioned router.

### `POST /api/v1/analyze-video`

Upload a short video for audio–visual feature extraction.

**Request**

- **Content type**: `multipart/form-data`
- **Field name**: `file`
- **File**: client-provided filename must use an allowed extension; first bytes are checked for common containers (ISO BMFF `ftyp`, AVI `RIFF`, Matroska EBML).
- Rejects obvious non-binary `Content-Type` values such as `text/*` or `application/json`.

**cURL example**

```bash
curl -s -X POST "http://localhost:8000/api/v1/analyze-video" \
  -F "file=@/path/to/clip.mp4;type=video/mp4"
```

**Successful response** `200` — JSON shape:

```json
{
  "facial_features": {
    "frames_analyzed": 24,
    "total_face_instances": 3,
    "landmark_backend": "opencv_haar_bbox_heuristic",
    "per_frame": [
      {
        "frame_index": 0,
        "faces": [
          {
            "landmark_count": 5,
            "landmarks_normalized": [{ "x": 0.12, "y": 0.34, "z": 0.0 }],
            "bounding_box": { "x": 120, "y": 80, "w": 200, "h": 260 },
            "embedding": [0.01, -0.02, "..."],
            "embedding_dim": 256,
            "embedding_model": "opencv_grayscale_16x16_patch_l2"
          }
        ]
      }
    ]
  },
  "audio_features": {
    "status": "ok",
    "mfcc": {
      "shape": [13, 375],
      "mean": [],
      "std": []
    },
    "pitch": {
      "voiced_fraction": 0.4,
      "mean_f0_hz": 180.5,
      "f0_std_hz": 12.3,
      "spectral_flatness_mean": 0.15
    },
    "spectral": {
      "centroid_hz": { "mean": 1200.0, "std": 200.0 },
      "bandwidth_hz": { "mean": 800.0, "std": 100.0 },
      "rolloff_hz": { "mean": 3500.0, "std": 400.0 },
      "zcr": { "mean": 0.08, "std": 0.02 }
    },
    "duration_seconds": 3.5,
    "sample_rate": 16000
  },
  "metadata": {
    "duration": 3.5,
    "num_frames": 105,
    "num_frames_sampled": 24,
    "fps": 30.0,
    "width": 720,
    "height": 1280
  }
}
```

**Notes**

- **Landmarks**: Five heuristic points per face (OpenCV Haar), normalised x/y in image space.
- **Face embedding**: **256**-d **L2-normalized** grayscale **16×16** patch (no deep model). For ResNet / MediaPipe, install `requirements-ml.txt` and restore the older feature modules if needed.
- **Audio**: If FFmpeg is unavailable or the file has no decodable audio, `audio_features` contains `status: "skipped"` plus a `reason` / `detail` instead of MFCC/pitch/spectral blocks.

**Error responses**

| Code | When |
|------|------|
| `400` | Missing/invalid extension, empty body, bad container magic, disallowed `Content-Type` |
| `413` | Payload larger than `MAX_VIDEO_UPLOAD_BYTES` |
| `422` | Video file cannot be opened or decoded by OpenCV |
| `500` | Unexpected processing error (message is generic; see server logs) |

## Architecture (processing modules)

| Module | Role |
|--------|------|
| `app/services/video_processing.py` | OpenCV metadata + uniform frame sampling; FFmpeg CLI → temporary WAV |
| `app/services/audio_processing.py` | MFCC, pitch, spectral features via NumPy/SciPy |
| `app/services/feature_extraction.py` | OpenCV Haar, heuristic landmarks, 16×16 patch embedding |
| `app/api/v1/endpoints/analyze.py` | Upload validation, `asyncio.to_thread` for CPU-heavy work, temp file lifecycle |

## Security & privacy

- **Validation**: extension allowlist, size cap, container sniffing, basic `Content-Type` sanity checks.
- **Retention**: uploads and extracted WAV files are **removed in a `finally` block** after analysis.
- **Errors**: client-facing messages avoid leaking stack traces; use logs for debugging.

## Tests

```bash
pytest app/tests/ -q
```

Includes health checks and upload validation tests for `/api/v1/analyze-video` (without requiring a real encoded video file).
