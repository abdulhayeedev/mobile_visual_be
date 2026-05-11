# API reference

**Base URL (local default):** `http://localhost:8000`  
**Versioned prefix:** `/api/v1`

Unless stated otherwise, successful responses use `Content-Type: application/json; charset=utf-8`.

---

## Errors

### `HTTPException` (4xx / 5xx)

```json
{
  "detail": "Human-readable message string"
}
```

### Validation error (`422 Unprocessable Entity`, JSON bodies)

FastAPI / Pydantic may return:

```json
{
  "detail": [
    {
      "type": "value_error",
      "loc": ["body", "participant_email"],
      "msg": "value is not a valid email address",
      "input": "..."
    }
  ]
}
```

---

## Global behaviour

- **Security headers** on responses: `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`.
- **CORS:** `CORS_ALLOW_ORIGINS` in app settings (default `*` in development).
- **Trusted hosts:** if `ALLOWED_HOSTS` is set (comma-separated), non-matching `Host` headers receive `400`.

---

## Authentication

Most **versioned** routes require a **Bearer JWT** access token:

```http
Authorization: Bearer <access_token>
```

| Concern | Detail |
|--------|--------|
| **Access token** | Short-lived; payload includes `"typ": "access"` and subject `sub` = user id (string). |
| **Refresh token** | Longer-lived; use only with `POST /api/v1/auth/refresh`; payload includes `"typ": "refresh"`. |
| **Signing** | HS256 with `SECRET_KEY` (see `app/core/config.py`). |

**Public (no Bearer header):** `GET /`, `GET /health`, `GET /api/v1/health`, `GET /api/v1/consent/policy`, `POST /api/v1/consent/register`, `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `POST /api/v1/auth/refresh`.

**Protected (Bearer required):** `POST /api/v1/analyze-video`, `POST /api/v1/analyze-video-hf`, `POST /api/v1/analyze-audio`, `POST /api/v1/multimodal-predict`, `GET /api/v1/auth/me`, and all **library / history** routes under `/api/v1/videos` and `/api/v1/analysis-jobs`.

Typical failures: `401` missing/invalid/expired access token or wrong token type; `403` disabled user (`is_active` false).

---

## Endpoint summary

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| `GET` | `/` | No | App name and version |
| `GET` | `/health` | No | Liveness (same payload as `/api/v1/health`) |
| `GET` | `/api/v1/health` | No | Liveness under versioned API |
| `POST` | `/api/v1/auth/register` | No | Create account; returns user + JWT pair |
| `POST` | `/api/v1/auth/login` | No | Sign in; returns user + JWT pair |
| `POST` | `/api/v1/auth/refresh` | No | New access token from refresh token |
| `GET` | `/api/v1/auth/me` | Yes | Current user profile |
| `GET` | `/api/v1/consent/policy` | No | Current consent text and version |
| `POST` | `/api/v1/consent/register` | No | Register/update research consent (JSON body) |
| `POST` | `/api/v1/analyze-video` | Yes | Upload video, analyse, persist job + features |
| `POST` | `/api/v1/analyze-video-hf` | Yes | Upload video; HF image-classification on first frames (ephemeral, no DB job) |
| `POST` | `/api/v1/analyze-audio` | Yes | Upload WAV/FLAC; HF audio-classification (ephemeral; no MP3) |
| `POST` | `/api/v1/multimodal-predict` | Yes | Upload **video** + **audio**; Wav2Vec2 ER + MobileNetV2 fusion (ephemeral) |
| `GET` | `/api/v1/videos` | Yes | **History:** your videos (library list, last job status) |
| `GET` | `/api/v1/videos/{video_id}/analysis-jobs` | Yes | **History:** jobs for one of your videos |
| `GET` | `/api/v1/analysis-jobs` | Yes | **History:** your analysis jobs (status filter) |
| `GET` | `/api/v1/analysis-jobs/{job_id}` | Yes | One job; optional stored feature JSON |

**OpenAPI UI:** `GET /docs` (Swagger), `GET /redoc`.

---

## `GET /`

### Request

| Item | Value |
|------|--------|
| **Body** | None |
| **Query** | None |

### Response `200 OK`

| Field | Type | Description |
|-------|------|-------------|
| `app` | string | `APP_NAME` from server config |
| `version` | string | `APP_VERSION` from server config |

### Example

```json
{
  "app": "Audio Visual Analysis Backend",
  "version": "1.0.0"
}
```

---

## `GET /health`

Same semantics as `GET /api/v1/health` (duplicate route for load balancers and probes). **No authentication.**

Use this (or `/api/v1/health`) for liveness: if the process responds, `status` is `"ok"`.

### Request

No body, no required query parameters.

### Response `200 OK`

| Field | Type | Description |
|-------|------|-------------|
| `status` | string | `"ok"` when the server is handling requests |
| `service` | string | Same as `app` on `GET /` (`APP_NAME`) |
| `version` | string | Application version string (`APP_VERSION`) |

### Example

```json
{
  "status": "ok",
  "service": "Audio Visual Analysis Backend",
  "version": "1.0.0"
}
```

---

## `GET /api/v1/health`

**No authentication.** Same JSON as [`GET /health`](#get-health).

### Request

No body, no required query parameters.

### Response `200 OK`

Same fields as [`GET /health`](#get-health).

---

## `POST /api/v1/auth/register`

Creates a **password-based** account (separate from `POST /api/v1/consent/register`, which is for research consent and session rows). Returns JWT **access** and **refresh** tokens.

### Request

| Item | Value |
|------|--------|
| **Content-Type** | `application/json` |
| **Body** | JSON object (`UserRegisterRequest`) |

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `email` | string | Yes | Valid email | Stored lowercased after trim |
| `password` | string | Yes | 8–128 characters | Hashed server-side |
| `full_name` | string | Yes | 1–255 characters | Display name |

#### Example request body

```json
{
  "email": "researcher@example.com",
  "password": "secure-password",
  "full_name": "A. Researcher"
}
```

### Response `201 Created` (`AuthResponse`)

| Field | Type | Description |
|-------|------|-------------|
| `user` | object | `UserPublic`: `id`, `email`, `full_name`, `is_active` |
| `access_token` | string | JWT access token |
| `refresh_token` | string | JWT refresh token |
| `token_type` | string | Always `"bearer"` |

### Error responses

| HTTP | When |
|------|------|
| `409` | Email already registered |
| `422` | Validation error (email/password/full_name) |

---

## `POST /api/v1/auth/login`

### Request

| Item | Value |
|------|--------|
| **Content-Type** | `application/json` |
| **Body** | JSON object (`UserLoginRequest`) |

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `email` | string | Yes | Valid email (normalized like register) |
| `password` | string | Yes | Account password |

#### Example request body

```json
{
  "email": "researcher@example.com",
  "password": "secure-password"
}
```

### Response `200 OK` (`AuthResponse`)

Same shape as [`POST /api/v1/auth/register`](#post-apiv1authregister).

### Error responses

| HTTP | When |
|------|------|
| `401` | Wrong email or password |
| `403` | Account disabled (`is_active` false) |

---

## `POST /api/v1/auth/refresh`

Exchange a valid **refresh** token for a new **access** token (refresh token is not rotated).

### Request

| Item | Value |
|------|--------|
| **Content-Type** | `application/json` |
| **Body** | JSON object (`RefreshRequest`) |

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `refresh_token` | string | Yes | JWT from login or register |

### Response `200 OK` (`AccessTokenResponse`)

| Field | Type | Description |
|-------|------|-------------|
| `access_token` | string | New JWT access token |
| `token_type` | string | `"bearer"` |

### Error responses

| HTTP | When |
|------|------|
| `401` | Invalid/expired refresh token, wrong `typ`, missing user, or inactive user |

---

## `GET /api/v1/auth/me`

Returns the authenticated user. Requires `Authorization: Bearer <access_token>`.

### Response `200 OK` (`UserPublic`)

| Field | Type | Description |
|-------|------|-------------|
| `id` | integer | User primary key |
| `email` | string | Email on file |
| `full_name` | string | Display name |
| `is_active` | boolean | Whether login is allowed |

### Error responses

| HTTP | When |
|------|------|
| `401` | Missing or invalid access token |

---

## `GET /api/v1/consent/policy`

Returns the policy the mobile app must show before calling `POST /api/v1/consent/register`. The `version` value must be sent back as `consent_version` on register.

### Request

No body, no required query parameters.

### Response `200 OK`

| Field | Type | Description |
|-------|------|-------------|
| `version` | string | Policy version (e.g. `"1.0.0"` from `app/core/consent_policy.py`) |
| `title` | string | Short title for UI |
| `summary` | string | Plain-language summary |
| `full_text` | string | Full policy text |

### Example

```json
{
  "version": "1.0.0",
  "title": "Audio–visual research processing",
  "summary": "Short videos are analysed to extract non-identifying geometric and acoustic features...",
  "full_text": "..."
}
```

---

## `POST /api/v1/consent/register`

Creates or reuses a **user** by email, a **session** row keyed by `mobile_session_id`, and stores **consent**. Does **not** store uploaded video files.

### Request

| Item | Value |
|------|--------|
| **Content-Type** | `application/json` |
| **Body** | JSON object (see table below) |

#### JSON payload (`ConsentRegisterRequest`)

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `participant_email` | string | Yes | Valid email | Participant email (unique user key) |
| `participant_name` | string | Yes | 1–255 characters | Display name |
| `accepted` | boolean | Yes | — | Whether the user accepted the policy |
| `consent_version` | string | Yes | 1–32 characters | **Must equal** `version` from `GET /api/v1/consent/policy` |
| `mobile_session_id` | string | Yes | 8–128 characters | Opaque client session ID |

#### Example request body

```json
{
  "participant_email": "participant@example.com",
  "participant_name": "A. Participant",
  "accepted": true,
  "consent_version": "1.0.0",
  "mobile_session_id": "mobile-session-abc12345"
}
```

### Response `200 OK` (`ConsentRegisterResponse`)

| Field | Type | Description |
|-------|------|-------------|
| `user_id` | integer | Internal user ID |
| `video_session_id` | integer | Placeholder `videos.id` for this session |
| `consent_id` | integer | `consents.id` |
| `accepted` | boolean | Stored acceptance flag |
| `consent_version` | string | Stored policy version |
| `message` | string | Confirmation message |

#### Example response body

```json
{
  "user_id": 1,
  "video_session_id": 1,
  "consent_id": 1,
  "accepted": true,
  "consent_version": "1.0.0",
  "message": "Consent recorded for this session."
}
```

### Error responses

| HTTP | When |
|------|------|
| `400` | `consent_version` does not match current policy |
| `422` | Invalid JSON body (e.g. bad email, length violations) |

---

## `POST /api/v1/analyze-video`

Runs **OpenCV**-based video sampling, **Haar** face detection with heuristic landmarks, **NumPy/SciPy** audio features, and returns pooled summaries.

**Authentication:** `Authorization: Bearer <access_token>` (see [Authentication](#authentication)).

**Persistence:** For the authenticated user, the API creates a `Video` row (metadata only; `file_path` is `ephemeral:<temp name>`), an `AnalysisJob`, and on success a `FeatureResult` row with JSON feature blobs. The uploaded bytes are written under `TEMP_UPLOADS_DIR`, analysed, then **deleted**; there is **no** retained copy of the media file.

### Request

| Item | Value |
|------|--------|
| **Authorization** | `Bearer <access_token>` (required) |
| **Content-Type** | `multipart/form-data` |
| **Parts** | Exactly one file part (see below) |

#### Multipart part

| Part name | Type | Required | Description |
|-----------|------|----------|-------------|
| `file` | file | Yes | Video binary stream |

**Rules**

- **`file`** must have a **filename** whose suffix is one of:  
  `.mp4`, `.mov`, `.m4v`, `.webm`, `.avi`, `.mkv`
- Max size: **50 MiB** (config: `MAX_VIDEO_UPLOAD_BYTES`).
- First bytes must match a supported container (e.g. ISO BMFF `ftyp`, AVI `RIFF`, Matroska EBML).
- If `Content-Type` is sent, these are rejected: `text/*`, `application/json`, `application/xml`.  
  Typical allowed values: `video/*`, `application/octet-stream`.

#### cURL example

```bash
curl -s -X POST "http://localhost:8000/api/v1/analyze-video" \
  -H "Accept: application/json" \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN" \
  -F "file=@/path/to/clip.mp4;type=video/mp4"
```

#### Frontend (Axios / fetch / React Native)

This route is registered on the FastAPI app as **`POST /api/v1/analyze-video`** (router prefix `/api/v1` + path `/analyze-video`). If your HTTP client sets `baseURL` to the **API host only** (e.g. `http://localhost:8000`), use path **`/api/v1/analyze-video`**. If `baseURL` already ends with **`/api/v1`**, use **`/analyze-video`** only — avoid duplicating `/api/v1`.

| Requirement | Detail |
|---------------|--------|
| **Multipart field name** | Must be **`file`** (same as cURL `-F "file=..."`). |
| **Filename** | The chosen `File` / `Blob` must carry a **real filename** with an allowed suffix (e.g. `clip.mp4`); the server reads the extension from the multipart filename. |
| **Auth** | Header **`Authorization: Bearer <access_token>`** (login/register first). |
| **`Content-Type`** | Build a **`FormData`** body and **do not** set `Content-Type` yourself; the client must send the multipart boundary (Axios: pass `formData` as body and omit `Content-Type`, or rely on the interceptor default). |

**Axios example** (aligns with `.post('/api/v1/analyze-video', formData, { headers: { Authorization: ... } })` when `baseURL` is the server root):

```javascript
const formData = new FormData();
formData.append('file', fileObject); // File from <input type="file"> or picker; name must be "file"

await api.post('/api/v1/analyze-video', formData, {
  headers: {
    Authorization: `Bearer ${accessToken}`,
    Accept: 'application/json',
    // Do NOT set Content-Type here — the browser sets multipart boundaries
  },
});
```

**fetch example:**

```javascript
const formData = new FormData();
formData.append('file', fileObject, fileObject.name);

const res = await fetch(`${API_BASE}/api/v1/analyze-video`, {
  method: 'POST',
  headers: {
    Authorization: `Bearer ${accessToken}`,
    Accept: 'application/json',
  },
  body: formData,
});
```

### Response `200 OK` (`VideoAnalysisResponse`)

Top-level keys:

| Field | Type | Description |
|-------|------|-------------|
| `video_id` | integer | Persisted `videos.id` for this upload (owner = caller). Listed via `GET /api/v1/videos`. |
| `job_id` | integer | Persisted `analysis_jobs.id` for this run. |
| `facial_features` | object | Per-frame face results (see below) |
| `audio_features` | object | Audio pipeline output or skip object |
| `metadata` | object | Video timing and geometry |
| `aggregated_features` | object | Pooled statistics across frames |

---

### `metadata` object

| Field | Type | Description |
|-------|------|-------------|
| `duration` | number | Duration in seconds (from OpenCV / container) |
| `num_frames` | integer | Total frame count reported by decoder |
| `num_frames_sampled` | integer | Frames actually analysed (≤ `MAX_FRAMES_TO_SAMPLE`) |
| `fps` | number | Frames per second if known, else `0` |
| `width` | integer | Frame width in pixels |
| `height` | integer | Frame height in pixels |

---

### `facial_features` object

| Field | Type | Description |
|-------|------|-------------|
| `frames_analyzed` | integer | Number of sampled frames processed |
| `total_face_instances` | integer | Face detections counted across frames |
| `landmark_backend` | string | Always `opencv_haar_bbox_heuristic` in the default stack |
| `per_frame` | array | One element per sampled frame |

#### `per_frame[]` element

| Field | Type | Description |
|-------|------|-------------|
| `frame_index` | integer | Frame index in the source video |
| `faces` | array | Zero or more face objects |

#### `faces[]` element (per face)

| Field | Type | Description |
|-------|------|-------------|
| `landmark_count` | integer | Number of landmark points (typically **5** heuristic points) |
| `landmarks_normalized` | array | Objects `{ "x", "y", "z" }` in normalised image coordinates (`z` often `0`) |
| `bounding_box` | object | `{ "x", "y", "w", "h" }` in pixels |
| `embedding` | array \| null | **256** floats, L2-normalised **16×16** grayscale patch; `null` if crop invalid |
| `embedding_dim` | integer | Length of `embedding`, or `0` |
| `embedding_model` | string | `opencv_grayscale_16x16_patch_l2` |
| `head_pose_deg` | object \| null | `pitch_deg`, `yaw_deg`, `roll_deg`, `method` if solvable; else `null` (needs dense landmarks) |
| `gaze` | object \| null | Usually `null` without iris landmarks |
| `expression_geometry` | object | `{ "dim", "vector", "method" }` — scale-normalised geometric descriptor |

---

### `audio_features` object

#### When `status` is `"ok"` (audio decoded)

| Field | Type | Description |
|-------|------|-------------|
| `status` | string | `"ok"` |
| `mfcc` | object | `shape` `[n_mfcc, n_frames]`, `mean`, `std` (length `n_mfcc`, default **13**) |
| `pitch` | object | `voiced_fraction`, `mean_f0_hz`, `f0_std_hz`, `spectral_flatness_mean` (nullable) |
| `spectral` | object | `centroid_hz`, `bandwidth_hz`, `rolloff_hz`, `zcr` — each `{ "mean", "std" }` |
| `duration_seconds` | number | Audio length in seconds |
| `sample_rate` | integer | Sample rate (e.g. **16000**) |
| `speech_embedding` | object | Lightweight speech vector (see below) |

#### `speech_embedding` (when audio OK)

| Field | Type | Description |
|-------|------|-------------|
| `status` | string | `"ok"` |
| `embedding` | array | **13** floats, L2-normalised MFCC mean |
| `dim` | integer | **13** |
| `model` | string | `mfcc_mean_l2norm_lightweight` |

#### When audio is skipped

| Field | Type | Description |
|-------|------|-------------|
| `status` | string | `"skipped"` |
| `reason` | string | e.g. `audio_extraction_unavailable`, `audio_processing_failed` |
| `detail` | string | Human-readable explanation |

---

### `aggregated_features` object

| Field | Type | Description |
|-------|------|-------------|
| `face_appearance_embedding_pooled` | object | `count`, `mean`, `std` over all face embeddings (256-d when present) |
| `expression_geometry_pooled` | object | `count`, `mean`, `std` over `expression_geometry.vector` |
| `head_pose_mean_deg` | object | `pitch`, `yaw`, `roll` — mean degrees or `null` if none |
| `audio` | object | If audio OK: `mfcc_mean`, `pitch_mean_f0_hz`, `speech_embedding_dim`, `speech_embedding_model`, or nested `speech_embedding`; if skipped: `status`, `reason` |

---

### Full response example (valid JSON; long vectors shortened)

When a face crop is valid, `embedding` contains **256** floats and `embedding_dim` is **256**; `mfcc.mean` / `mfcc.std` each have **13** elements. The JSON below uses `null` / shorter arrays only to keep the sample small.

```json
{
  "video_id": 42,
  "job_id": 99,
  "facial_features": {
    "frames_analyzed": 3,
    "total_face_instances": 1,
    "landmark_backend": "opencv_haar_bbox_heuristic",
    "per_frame": [
      {
        "frame_index": 0,
        "faces": [
          {
            "landmark_count": 5,
            "landmarks_normalized": [
              { "x": 0.35, "y": 0.4, "z": 0.0 },
              { "x": 0.65, "y": 0.4, "z": 0.0 },
              { "x": 0.5, "y": 0.55, "z": 0.0 },
              { "x": 0.35, "y": 0.72, "z": 0.0 },
              { "x": 0.65, "y": 0.72, "z": 0.0 }
            ],
            "bounding_box": { "x": 120, "y": 80, "w": 200, "h": 240 },
            "embedding": null,
            "embedding_dim": 0,
            "embedding_model": "opencv_grayscale_16x16_patch_l2",
            "head_pose_deg": null,
            "gaze": null,
            "expression_geometry": {
              "dim": 5,
              "vector": [0.2, 0.31, 0.18, 0.22, 0.09],
              "method": "landmark_ratio_heuristic_5pt"
            }
          }
        ]
      }
    ]
  },
  "audio_features": {
    "status": "ok",
    "mfcc": {
      "shape": [13, 42],
      "mean": [-12.5, -8.2, -5.1, -3.0, -2.1, -1.5, -1.0, -0.8, -0.5, -0.3, -0.2, -0.1, 0.0],
      "std": [1.2, 0.9, 0.7, 0.6, 0.5, 0.4, 0.35, 0.3, 0.25, 0.2, 0.15, 0.1, 0.05]
    },
    "pitch": {
      "voiced_fraction": 0.3,
      "mean_f0_hz": 150.0,
      "f0_std_hz": 5.0,
      "spectral_flatness_mean": 0.12
    },
    "spectral": {
      "centroid_hz": { "mean": 1400.0, "std": 100.0 },
      "bandwidth_hz": { "mean": 800.0, "std": 50.0 },
      "rolloff_hz": { "mean": 3500.0, "std": 200.0 },
      "zcr": { "mean": 0.07, "std": 0.01 }
    },
    "duration_seconds": 2.5,
    "sample_rate": 16000,
    "speech_embedding": {
      "status": "ok",
      "embedding": [0.08, -0.12, 0.05, 0.02, -0.03, 0.01, -0.01, 0.04, -0.02, 0.0, 0.03, -0.04, 0.02],
      "dim": 13,
      "model": "mfcc_mean_l2norm_lightweight"
    }
  },
  "metadata": {
    "duration": 2.5,
    "num_frames": 75,
    "num_frames_sampled": 3,
    "fps": 30.0,
    "width": 640,
    "height": 480
  },
  "aggregated_features": {
    "face_appearance_embedding_pooled": {
      "count": 0,
      "mean": [],
      "std": []
    },
    "expression_geometry_pooled": {
      "count": 1,
      "mean": [0.2, 0.31, 0.18, 0.22, 0.09],
      "std": [0.0, 0.0, 0.0, 0.0, 0.0]
    },
    "head_pose_mean_deg": { "pitch": null, "yaw": null, "roll": null },
    "audio": {
      "mfcc_mean": [-12.5, -8.2, -5.1, -3.0, -2.1, -1.5, -1.0, -0.8, -0.5, -0.3, -0.2, -0.1, 0.0],
      "pitch_mean_f0_hz": 150.0,
      "speech_embedding_dim": 13,
      "speech_embedding_model": "mfcc_mean_l2norm_lightweight"
    }
  }
}
```

### Error responses (`POST /api/v1/analyze-video`)

| HTTP | When |
|------|------|
| `401` | Missing or invalid access token |
| `401` | Wrong token type (e.g. refresh token used as access) |
| `400` | Missing filename, bad extension, empty file, invalid container magic, blocked `Content-Type` |
| `413` | File larger than max upload size |
| `422` | Video cannot be opened/decoded |
| `500` | Unexpected server error during analysis |

---

## `POST /api/v1/analyze-video-hf`

Runs **Hugging Face** ``image-classification`` on the **first few** decoded frames (OpenCV), using the default model resolved by ``transformers.pipeline("image-classification")``. Intended as a lightweight alternative to the full feature pipeline on ``POST /api/v1/analyze-video``.

**Authentication:** `Authorization: Bearer <access_token>`.

**Persistence:** None. The upload is written under ``TEMP_UPLOADS_DIR``, classified, then **deleted**. No ``Video`` / ``AnalysisJob`` rows are created.

**Dependencies:** Install the ML stack (``requirements-ml.txt``) plus ``transformers``; without them the server returns **503** with an explanatory ``detail`` string.

### Request

Same multipart rules as [`POST /api/v1/analyze-video`](#post-apiv1analyze-video) for the **video** part: field name ``file``, allowed extensions, 50 MiB max, container magic sniff, and blocked ``Content-Type`` values for ``text/*`` / JSON / XML.

Additional behaviour:

| Item | Value |
|------|--------|
| **Frames** | Up to **5** consecutive frames from the start of the file (config: ``HF_CLASSIFY_MAX_FRAMES``). |

### Response `200 OK` (`VideoHFClassificationResponse`)

| Field | Type | Description |
|-------|------|-------------|
| `type` | string | Always `"video"` |
| `frames_analyzed` | integer | Number of frames passed to the classifier |
| `predictions` | array | One object per frame: `label` (string), `score` (number, top-1 confidence) |
| `metadata` | object | Same shape as full video analyse: `duration`, `num_frames`, `num_frames_sampled`, `fps`, `width`, `height` |

### Error responses

| HTTP | When |
|------|------|
| `401` | Missing or invalid access token |
| `400` / `413` / `422` | Same classes of upload/validation errors as full video analyse |
| `503` | Torch / ``transformers`` / model weights not available |

---

## `POST /api/v1/analyze-audio`

Decodes **WAV** or **FLAC** with **torchaudio** (in memory), truncates to the first **5** seconds (config: ``HF_CLASSIFY_MAX_AUDIO_SECONDS``), and runs ``transformers.pipeline("audio-classification")``. **MP3** and other formats that need ffmpeg-backed decoders are **not** supported here.

**Authentication:** `Authorization: Bearer <access_token>`.

**Persistence:** None.

**Dependencies:** Same as ``analyze-video-hf`` (``requirements-ml.txt`` + ``transformers``); missing stack → **503**.

### Request

| Item | Value |
|------|--------|
| **Content-Type** | ``multipart/form-data`` |
| **Part** | ``file`` — filename suffix **``.wav``** or **``.flac``** |
| **Max size** | **20 MiB** (``MAX_AUDIO_UPLOAD_BYTES``) |
| **Magic** | WAV: ``RIFF`` … ``WAVE``; FLAC: ``fLaC`` at offset 0 |

#### Frontend (Axios / fetch)

Registered as **`POST /api/v1/analyze-audio`**. Same `baseURL` rules as **POST /api/v1/analyze-video** above: use full path **`/api/v1/analyze-audio`** when the HTTP client’s base URL is the server root (e.g. `http://localhost:8000`).

| Requirement | Detail |
|---------------|--------|
| **Multipart field name** | **`file`** |
| **Filename** | Must end with **`.wav`** or **`.flac`** (e.g. `recording.wav`). |
| **Auth** | **`Authorization: Bearer <access_token>`** |
| **`Content-Type`** | Use **`FormData`**; do not manually set multipart `Content-Type`. |

**Axios:**

```javascript
const formData = new FormData();
formData.append('file', audioFile); // .wav or .flac only

await api.post('/api/v1/analyze-audio', formData, {
  headers: {
    Authorization: `Bearer ${accessToken}`,
    Accept: 'application/json',
  },
});
```

**fetch:**

```javascript
const formData = new FormData();
formData.append('file', audioFile, audioFile.name);

const res = await fetch(`${API_BASE}/api/v1/analyze-audio`, {
  method: 'POST',
  headers: {
    Authorization: `Bearer ${accessToken}`,
    Accept: 'application/json',
  },
  body: formData,
});
```

### Response `200 OK` (`AudioHFClassificationResponse`)

| Field | Type | Description |
|-------|------|-------------|
| `type` | string | Always `"audio"` |
| `sample_rate` | integer | Sample rate reported by torchaudio |
| `prediction` | object | Top-1: `label`, `score` |

### Error responses

| HTTP | When |
|------|------|
| `401` | Missing or invalid access token |
| `400` | Bad extension, empty file, wrong magic, or audio cannot be decoded / classified |
| `413` | File larger than max audio upload size |
| `503` | ML stack not installed |

---

## `POST /api/v1/multimodal-predict`

Runs the same **idea** as a standalone **multimodal** predict script: **OpenCV** reads the first few video frames → **MobileNetV2** global-pooled visual features → **librosa** + **superb/wav2vec2-base-superb-er** audio logits → a small **fusion MLP**. **FFmpeg is not required** for this route (video via OpenCV; audio via librosa from WAV/FLAC bytes).

**Authentication:** `Authorization: Bearer <access_token>`.

**Persistence:** None.

**Dependencies:** `requirements-ml.txt` (torch, torchvision, transformers, librosa). Missing stack → **503**.

**Fusion weights:** The MLP starts from random weights unless you set env **`MULTIMODAL_FUSION_CHECKPOINT`** to a `.pt` file containing a compatible `state_dict`. The JSON field **`fusion_checkpoint_loaded`** reports whether a checkpoint was applied.

### Request

| Item | Value |
|------|-------|
| **Content-Type** | `multipart/form-data` |
| **Part `video`** | Same rules as [`POST /api/v1/analyze-video-hf`](#post-apiv1analyze-video-hf) (allowed extensions, container magic, size cap, bad `Content-Type` blocked). |
| **Part `audio`** | Same rules as [`POST /api/v1/analyze-audio`](#post-apiv1analyze-audio): **`.wav`** or **`.flac`**, 20 MiB max, WAV/FLAC magic. |
| **Frames** | Up to **8** frames from the start of the video (config: `MULTIMODAL_MAX_FRAMES`). |

#### Frontend (Axios / fetch)

Use multipart field names **`video`** and **`audio`** (not `file`).

**Axios:**

```javascript
const formData = new FormData();
formData.append('video', videoFile, videoFile.name);
formData.append('audio', audioFile, audioFile.name);

await api.post('/api/v1/multimodal-predict', formData, {
  headers: {
    Authorization: `Bearer ${accessToken}`,
    Accept: 'application/json',
  },
});
```

**fetch:**

```javascript
const formData = new FormData();
formData.append('video', videoFile, videoFile.name);
formData.append('audio', audioFile, audioFile.name);

const res = await fetch(`${API_BASE}/api/v1/multimodal-predict`, {
  method: 'POST',
  headers: {
    Authorization: `Bearer ${accessToken}`,
    Accept: 'application/json',
  },
  body: formData,
});
```

### Response `200 OK` (`MultimodalEmotionPredictResponse`)

| Field | Type | Description |
|-------|------|-------------|
| `type` | string | Always `"multimodal"` |
| `emotion_class` | integer | Argmax over fusion logits |
| `emotion_label` | string or null | From Wav2Vec2 `id2label` when available |
| `fusion_logits` | array of numbers | Raw fusion head output |
| `audio_logits` | array of numbers | Wav2Vec2 logits |
| `audio_emotion_class` | integer | Argmax over `audio_logits` alone |
| `num_video_frames_used` | integer | Frames successfully read (≤ `MULTIMODAL_MAX_FRAMES`) |
| `fusion_checkpoint_loaded` | boolean | Whether fusion weights were loaded from disk |

### Error responses

| HTTP | When |
|------|------|
| `401` | Missing or invalid access token |
| `400` / `413` | Invalid video or audio part (extension, magic, size, `Content-Type`) |
| `422` | Video/audio could not be processed |
| `503` | ML stack or models unavailable |

---

## `GET /api/v1/videos`

**Authentication:** Bearer access token required. Results are **always** scoped to the **current user** (no `user_id` query parameter).

Paginated list for the **Videos** library / **upload history** page: filename search, formatted size, upload time, and status of the **latest** analysis job.

### Query parameters

| Name | Type | Default | Description |
|------|------|---------|-------------|
| `search` | string | — | Case-insensitive substring of `original_filename`. |
| `exclude_session_placeholders` | boolean | `true` | Hide consent session rows (`file_path` like `session:…`). |
| `skip` | integer | `0` | Offset for pagination. |
| `limit` | integer | `50` | Page size (1–200). |

### Error responses

| HTTP | When |
|------|------|
| `401` | Missing or invalid access token |

### Response `200 OK`

| Field | Type | Description |
|-------|------|-------------|
| `items` | array | Video rows (see below). |
| `total` | integer | Total rows matching filters (not just this page). |

Each element of `items`:

| Field | Type | Description |
|-------|------|-------------|
| `id` | integer | Video primary key. |
| `filename` | string | Original filename (display). |
| `size_bytes` | integer \| null | Stored size if known. |
| `size_display` | string | Human-readable size (e.g. `42.3 MB`) or `—`. |
| `uploaded_at` | string (ISO 8601) | Video row `created_at`. |
| `duration_seconds` | number \| null | Media duration if known. |
| `last_job_status` | string \| null | `queued`, `processing`, `completed`, `failed`, or `null` if no jobs. |
| `last_job_id` | integer \| null | Id of the latest job for this video. |
| `job_count` | integer | Number of analysis jobs for this video. |

**Note:** `queued` in JSON is the API name for the database value `pending`.

---

## `GET /api/v1/videos/{video_id}/analysis-jobs`

**Authentication:** Bearer access token required. Only videos **owned by the current user** are visible; otherwise the API responds `404` (same as unknown id).

All analysis jobs for a single video (newest first). Same pagination and list shape as `GET /api/v1/analysis-jobs`.

### Query parameters

| Name | Type | Default | Description |
|------|------|---------|-------------|
| `skip` | integer | `0` | Offset. |
| `limit` | integer | `50` | Page size (1–200). |

### Errors

| HTTP | When |
|------|------|
| `401` | Missing or invalid access token |
| `404` | Unknown `video_id`, or video belongs to another user |

---

## `GET /api/v1/analysis-jobs`

**Authentication:** Bearer access token required. Lists **your** jobs only (no `user_id` query).

Paginated list for the **Analysis jobs** / **job history** page. Query name in the URL is **`status`** (not `status_filter`).

### Query parameters

| Name | Type | Default | Description |
|------|------|---------|-------------|
| `status` | string | `all` | `all`, `queued`, `pending`, `processing`, `completed`, or `failed`. `queued` and `pending` both filter DB `pending`. |
| `video_id` | integer | — | Filter by video (must be yours). |
| `skip` | integer | `0` | Offset. |
| `limit` | integer | `50` | Page size (1–200). |

### Error responses

| HTTP | When |
|------|------|
| `401` | Missing or invalid access token |
| `422` | Invalid `status` filter value |

### Response `200 OK`

| Field | Type | Description |
|-------|------|-------------|
| `items` | array | Job rows (see below). |
| `total` | integer | Total matching filters. |

Each element of `items`:

| Field | Type | Description |
|-------|------|-------------|
| `id` | integer | Job primary key. |
| `job_ref` | string | Display id, e.g. `job-42`. |
| `video_id` | integer | Associated video. |
| `filename` | string | That video’s original filename. |
| `status` | string | `queued`, `processing`, `completed`, `failed`. |
| `submitted_at` | string (ISO 8601) | Job `created_at`. |
| `duration_seconds` | number \| null | From the video row if set. |
| `has_results` | boolean | `true` if job is completed and at least one feature JSON field is stored. |
| `error_message` | string \| null | Present when status is `failed`. |

---

## `GET /api/v1/analysis-jobs/{job_id}`

**Authentication:** Bearer access token required. You can only load jobs belonging to your account.

Single job, optionally including parsed JSON from `feature_results`.

### Query parameters

| Name | Type | Default | Description |
|------|------|---------|-------------|
| `include_results` | boolean | `false` | When `true`, adds `results` with keys `visual_features`, `audio_features`, `multimodal_features`, `summary` (each parsed JSON or `null`). |

### Response `200 OK`

Same fields as a list item, plus:

| Field | Type | Description |
|-------|------|-------------|
| `started_at` | string \| null | When processing started. |
| `completed_at` | string \| null | When processing finished. |
| `results` | object \| null | Only when `include_results=true`. |

### Errors

| HTTP | When |
|------|------|
| `401` | Missing or invalid access token |
| `404` | Unknown `job_id`, or job belongs to another user |

---

## Batch script (offline)

`scripts/benchmark_feature_extraction.py` — processes a folder of videos locally using the same service modules; prints one JSON object per line. Not an HTTP endpoint.

---

## Configuration (reference)

Relevant defaults (override via `.env` / environment):

| Setting | Default | Used by |
|---------|---------|---------|
| `SECRET_KEY` | (dev placeholder) | JWT signing |
| `ALGORITHM` | `HS256` | JWT algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` (1 day) | Access token lifetime |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Refresh token lifetime |
| `MAX_VIDEO_UPLOAD_BYTES` | 52428800 | Analyse upload |
| `ALLOWED_VIDEO_EXTENSIONS` | `.mp4`, `.mov`, … | Analyse filename |
| `TEMP_UPLOADS_DIR` | (see `config`) | Ephemeral upload path |
| `MAX_FRAMES_TO_SAMPLE` | 36 | Analyse |
| `AUDIO_EXTRACT_SAMPLE_RATE` | 16000 | Audio pipeline |
| `MFCC_N_COEFF` | 13 | MFCC + speech embedding dim |

See `app/core/config.py` for the full list.
