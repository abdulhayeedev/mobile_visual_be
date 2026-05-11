# Hayee API reference

Base paths:

| Scope | Prefix | Notes |
|--------|--------|--------|
| Versioned API | `/api/v1` | Main application routes |
| Root | `/` | App metadata (no `/api/v1`) |

Unless stated otherwise, JSON bodies use `Content-Type: application/json` with UTF-8.

---

## Authentication

Protected routes expect an **access** JWT in the header:

```http
Authorization: Bearer <access_token>
```

Tokens are issued by `POST /api/v1/auth/register` and `POST /api/v1/auth/login`. Use `POST /api/v1/auth/refresh` with a **refresh** token to obtain a new access token.

Typical error when missing or invalid credentials: **401** with `{"detail": "..."}`.

---

## Global limits (defaults)

These come from app settings and can differ if overridden by environment variables.

| Setting | Default |
|---------|---------|
| Max video upload size | 50 MiB |
| Allowed video filename extensions | `.mp4`, `.mov`, `.m4v`, `.webm`, `.avi`, `.mkv` |
| Max audio upload size (HF / multimodal audio part) | 20 MiB |
| Allowed audio extensions | `.wav`, `.flac` |
| Frames used for rule-based video heuristics (`analyze-video-hf`) | 5 (`HF_CLASSIFY_MAX_FRAMES`) |
| Audio seconds classified (`analyze-audio`) | First 5 s (`HF_CLASSIFY_MAX_AUDIO_SECONDS`) |
| Frames for full `analyze-video` sampling | Up to 36 |
| Frames for `multimodal-predict` vision branch | Up to 8 |

Video uploads are additionally checked for **container magic bytes** (e.g. `ftyp` for MP4/MOV). Blocked `Content-Type` values for uploads include `text/*`, `application/json`, and `application/xml`.

---

# Root (no `/api/v1`)

## `GET /`

**Auth:** None  

**Response** `200` — `application/json`

```json
{
  "app": "Audio Visual Analysis Backend",
  "version": "1.0.0"
}
```

(`APP_NAME` / `APP_VERSION` from configuration.)

---

## `GET /health`

**Auth:** None  

**Response** `200` — `application/json`

```json
{
  "status": "ok",
  "service": "Audio Visual Analysis Backend",
  "version": "1.0.0"
}
```

---

# API v1 — `/api/v1`

All paths below are prefixed with **`/api/v1`**.

---

## Health

### `GET /api/v1/health`

**Auth:** None  

**Response** `200` — same shape as `GET /health` (status, service, version).

---

## Auth

### `POST /api/v1/auth/register`

**Auth:** None  

**Request body** — `application/json`

| Field | Type | Constraints |
|-------|------|-------------|
| `email` | string | Valid email |
| `password` | string | 8–128 characters |
| `full_name` | string | 1–255 characters |

**Example payload**

```json
{
  "email": "user@example.com",
  "password": "securepass1",
  "full_name": "Ada Lovelace"
}
```

**Response** `201` — `application/json`

| Field | Type | Description |
|-------|------|-------------|
| `user` | object | `id`, `email`, `full_name`, `is_active` |
| `access_token` | string | JWT (access) |
| `refresh_token` | string | JWT (refresh) |
| `token_type` | string | Always `"bearer"` |

**Errors**

| Status | When |
|--------|------|
| 409 | Email already registered |

---

### `POST /api/v1/auth/login`

**Auth:** None  

**Request body** — `application/json`

| Field | Type |
|-------|------|
| `email` | string (email) |
| `password` | string |

**Example payload**

```json
{
  "email": "user@example.com",
  "password": "securepass1"
}
```

**Response** `200` — same shape as register (`user`, `access_token`, `refresh_token`, `token_type`).

**Errors**

| Status | When |
|--------|------|
| 401 | Wrong email/password |
| 403 | Account disabled (`is_active` false) |

---

### `POST /api/v1/auth/refresh`

**Auth:** None (uses refresh token in body)

**Request body** — `application/json`

| Field | Type |
|-------|------|
| `refresh_token` | string |

**Example payload**

```json
{
  "refresh_token": "<refresh_jwt>"
}
```

**Response** `200` — `application/json`

| Field | Type |
|-------|------|
| `access_token` | string |
| `token_type` | string (`"bearer"`) |

**Errors**

| Status | When |
|--------|------|
| 401 | Invalid, expired, or wrong-type token |

---

### `GET /api/v1/auth/me`

**Auth:** Bearer **access** token  

**Response** `200` — `application/json`

| Field | Type |
|-------|------|
| `id` | integer |
| `email` | string |
| `full_name` | string |
| `is_active` | boolean |

---

## Analysis

### `POST /api/v1/analyze-video`

**Auth:** Bearer access token  

**Content-Type:** `multipart/form-data`  

**Parts**

| Field name | Type | Description |
|------------|------|-------------|
| `file` | file | Video file; allowed extensions and size limits apply; container magic validated. |

**Response** `200` — `application/json`

| Field | Type | Description |
|-------|------|-------------|
| `facial_features` | object | Per-frame faces, landmarks, embeddings (structure depends on MediaPipe pipeline). |
| `audio_features` | object | MFCC / pitch / spectral summaries, speech embedding, or `{ "status": "skipped", ... }` if audio failed. |
| `metadata` | object | `duration`, `num_frames`, `num_frames_sampled`, `fps`, `width`, `height` |
| `aggregated_features` | object | Pooled summaries for downstream use. |
| `video_id` | integer | Persisted `Video` row id. |
| `job_id` | integer | Persisted `AnalysisJob` id. |

Creates a **Video** and **AnalysisJob**, stores feature blobs in **feature_results** when completed. Upload file is **not** kept on disk after processing.

**Typical errors**

| Status | When |
|--------|------|
| 400 | Bad extension, invalid container, blocked Content-Type, empty file |
| 413 | File larger than max video size |
| 401 / 403 | Missing or invalid token |
| 422 | Video could not be read |
| 500 | Internal analysis failure |

---

### `POST /api/v1/analyze-video-hf`

**Auth:** Bearer access token  

**Content-Type:** `multipart/form-data`  

**Parts**

| Field name | Type | Description |
|------------|------|-------------|
| `file` | file | Same video rules as `analyze-video`. |

**Response** `200` — `application/json`

Rule-based multimodal heuristics (brightness, motion from early frames; RMS and spectral centroid from demuxed audio). **No** database rows.

| Field | Type | Description |
|-------|------|-------------|
| `type` | string | Always `"video"` |
| `frames_analyzed` | integer | Number of consecutive frames read for video features. |
| `predictions` | array | One element: `{ "label": string, "score": number }` (heuristic label; `score` is `1.0`). |
| `metadata` | object | Same keys as `VideoAnalysisMetadata` (`duration`, `num_frames`, `num_frames_sampled`, `fps`, `width`, `height`). |
| `heuristic_features` | object or null | When present, floats such as `frames_sampled`, `video_brightness`, `video_motion`, `audio_rms_energy`, `audio_spectral_centroid_hz`. |

**Typical errors:** 400 (upload), 401/403, 422 (no decodable frames).

---

### `POST /api/v1/analyze-audio`

**Auth:** Bearer access token  

**Content-Type:** `multipart/form-data`  

**Parts**

| Field name | Type | Description |
|------------|------|-------------|
| `file` | file | **WAV** or **FLAC** only; magic bytes validated. |

**Response** `200` — `application/json`

Requires **ML stack** (`torch`, `torchaudio`, `transformers`; see `requirements-ml.txt`).

| Field | Type | Description |
|-------|------|-------------|
| `type` | string | Always `"audio"` |
| `sample_rate` | integer | Decoder sample rate (Hz). |
| `prediction` | object | `{ "label": string, "score": number }` — top Hugging Face `audio-classification` result. |

**Typical errors**

| Status | When |
|--------|------|
| 400 | Bad extension, bad magic, invalid audio |
| 401 / 403 | Auth |
| 413 | File too large |
| 503 | ML stack not installed |

---

### `POST /api/v1/multimodal-predict`

**Auth:** Bearer access token  

**Content-Type:** `multipart/form-data`  

**Parts**

| Field name | Type | Description |
|------------|------|-------------|
| `video` | file | Same rules as `analyze-video-hf` video. |
| `audio` | file | WAV or FLAC; same rules as `analyze-audio`. |

**Response** `200` — `application/json`

Requires **ML stack** (`requirements-ml.txt`). Uses Wav2Vec2 ER + MobileNetV2 + fusion MLP (fusion weights random unless `MULTIMODAL_FUSION_CHECKPOINT` is set). **Ephemeral** — no DB persistence.

| Field | Type | Description |
|-------|------|-------------|
| `type` | string | Always `"multimodal"` |
| `emotion_class` | integer | Argmax over fusion logits. |
| `emotion_label` | string or null | From model `id2label` when available. |
| `fusion_logits` | array of number | Fusion head output. |
| `audio_logits` | array of number | Wav2Vec2 logits. |
| `audio_emotion_class` | integer | Argmax over audio logits alone. |
| `num_video_frames_used` | integer | Frames actually fed to vision branch. |
| `fusion_checkpoint_loaded` | boolean | Whether a fusion checkpoint was loaded. |

**Typical errors:** 400 (parts), 401/403, 422/500 (inference), 503 (ML stack).

---

## Consent

### `GET /api/v1/consent/policy`

**Auth:** None  

**Response** `200` — `application/json`

| Field | Type | Description |
|-------|------|-------------|
| `version` | string | Must be sent back as `consent_version` on register. |
| `title` | string | Short title |
| `summary` | string | Summary text |
| `full_text` | string | Full policy body |

---

### `POST /api/v1/consent/register`

**Auth:** None  

**Request body** — `application/json`

| Field | Type | Constraints |
|-------|------|-------------|
| `participant_email` | string | Email |
| `participant_name` | string | 1–255 chars |
| `accepted` | boolean | Whether the user accepted the policy |
| `consent_version` | string | Must **exactly** match `GET /consent/policy` → `version` |
| `mobile_session_id` | string | 8–128 chars, opaque client session id |

**Example payload**

```json
{
  "participant_email": "participant@example.com",
  "participant_name": "Study participant",
  "accepted": true,
  "consent_version": "1.0.0",
  "mobile_session_id": "sess-abc12345"
}
```

**Response** `200` — `application/json`

| Field | Type |
|-------|------|
| `user_id` | integer |
| `video_session_id` | integer (placeholder `Video` row id for the session) |
| `consent_id` | integer |
| `accepted` | boolean |
| `consent_version` | string |
| `message` | string |

**Errors**

| Status | When |
|--------|------|
| 400 | `consent_version` does not match current policy |

---

## Library

### `GET /api/v1/videos`

**Auth:** Bearer access token  

**Query parameters**

| Name | Type | Default | Description |
|------|------|---------|-------------|
| `search` | string | omitted | Case-insensitive substring on `original_filename` |
| `exclude_session_placeholders` | boolean | `true` | Exclude rows whose `file_path` starts with `session:` |
| `skip` | integer | `0` | Offset (≥ 0) |
| `limit` | integer | `50` | Page size (1–200) |

**Response** `200` — `application/json`

```json
{
  "items": [
    {
      "id": 1,
      "filename": "clip.mp4",
      "size_bytes": 1024000,
      "size_display": "1000.0 KB",
      "uploaded_at": "2026-04-19T12:00:00",
      "duration_seconds": 12.5,
      "last_job_status": "completed",
      "last_job_id": 10,
      "job_count": 1
    }
  ],
  "total": 1
}
```

`last_job_status` is `queued` | `processing` | `completed` | `failed`, or `null` if there are no jobs. Datetimes are ISO 8601 in JSON.

---

### `GET /api/v1/videos/{video_id}/analysis-jobs`

**Auth:** Bearer access token  

**Path**

| Param | Type |
|-------|------|
| `video_id` | integer |

**Query:** `skip` (default 0), `limit` (default 50, max 200).

**Response** `200` — `application/json`

```json
{
  "items": [
    {
      "id": 10,
      "job_ref": "job-10",
      "video_id": 1,
      "filename": "clip.mp4",
      "status": "completed",
      "submitted_at": "2026-04-19T12:00:05",
      "duration_seconds": 12.5,
      "has_results": true,
      "error_message": null
    }
  ],
  "total": 1
}
```

**Errors:** **404** if the video does not exist or is not owned by the current user.

---

### `GET /api/v1/analysis-jobs`

**Auth:** Bearer access token  

**Query parameters**

| Name | Type | Default | Description |
|------|------|---------|-------------|
| `status` | string | `all` | `all`, `queued`, `processing`, `completed`, or `failed` (`queued` maps to DB `pending`) |
| `video_id` | integer | omitted | Filter by video |
| `skip` | integer | `0` | Offset |
| `limit` | integer | `50` | Page size (1–200) |

**Response** `200` — same list shape as `/videos/{video_id}/analysis-jobs` (`items`, `total`).

**Errors:** **422** if `status` is not a supported value.

---

### `GET /api/v1/analysis-jobs/{job_id}`

**Auth:** Bearer access token  

**Path**

| Param | Type |
|-------|------|
| `job_id` | integer |

**Query parameters**

| Name | Type | Default | Description |
|------|------|---------|-------------|
| `include_results` | boolean | `false` | If `true`, attach parsed feature JSON |

**Response** `200` — `application/json`

List fields as in `AnalysisJobListItem`, plus:

| Field | Type | Description |
|-------|------|-------------|
| `started_at` | string (datetime) or null | Job start |
| `completed_at` | string (datetime) or null | Job completion |
| `results` | object or null | Present when `include_results=true` |

When `results` is non-null, it may contain:

| Key | Description |
|-----|-------------|
| `visual_features` | Parsed from stored JSON (or null) |
| `audio_features` | Parsed from stored JSON (or null) |
| `multimodal_features` | Parsed from stored JSON (or null) |
| `summary` | Parsed from stored JSON (or null) |

**Errors:** **404** if the job is missing or not owned by the user.

---

## Error body shape

Most validation and HTTP errors return FastAPI’s default JSON:

```json
{
  "detail": "Human-readable message or validation errors array"
}
```

For **422** validation on form/query/body, `detail` may be a **list** of objects with `loc`, `msg`, `type`.

---

## Quick endpoint index

| Method | Path | Auth |
|--------|------|------|
| `GET` | `/` | No |
| `GET` | `/health` | No |
| `GET` | `/api/v1/health` | No |
| `POST` | `/api/v1/auth/register` | No |
| `POST` | `/api/v1/auth/login` | No |
| `POST` | `/api/v1/auth/refresh` | No |
| `GET` | `/api/v1/auth/me` | Bearer |
| `POST` | `/api/v1/analyze-video` | Bearer |
| `POST` | `/api/v1/analyze-video-hf` | Bearer |
| `POST` | `/api/v1/analyze-audio` | Bearer |
| `POST` | `/api/v1/multimodal-predict` | Bearer |
| `GET` | `/api/v1/consent/policy` | No |
| `POST` | `/api/v1/consent/register` | No |
| `GET` | `/api/v1/videos` | Bearer |
| `GET` | `/api/v1/videos/{video_id}/analysis-jobs` | Bearer |
| `GET` | `/api/v1/analysis-jobs` | Bearer |
| `GET` | `/api/v1/analysis-jobs/{job_id}` | Bearer |

---

*Generated from the FastAPI route modules and Pydantic schemas in this repository. Default limits and app name/version reflect `app/core/config.py` and may be overridden by environment variables.*
