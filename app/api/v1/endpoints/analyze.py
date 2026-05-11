"""
Video upload and analysis endpoint.

Heavy CPU/IO work runs in a thread pool to avoid blocking the asyncio event loop.
Temporary files are always removed after processing.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.core.constants import JobStatus
from app.models.analysis_job import AnalysisJob
from app.models.feature_result import FeatureResult
from app.models.video import Video
from app.schemas.hf_analysis import (
    AudioHFClassificationResponse,
    HFClassificationResult,
    MultimodalEmotionPredictResponse,
    VideoHFClassificationResponse,
)
from app.schemas.video_analysis import VideoAnalysisMetadata, VideoAnalysisPayload, VideoAnalysisResponse
from app.services import (
    audio_processing,
    feature_aggregation,
    feature_extraction,
    hf_media_classification,
    multimodal_emotion,
    simple_multimodal_emotion,
    speech_embedding,
    video_processing,
)

logger = logging.getLogger(__name__)

router = APIRouter()


def _json_dumps_safe(data: Any) -> str:
    return json.dumps(data, default=str)


def _fail_analysis_job(db: Session, job_id: int, message: str) -> None:
    job = db.get(AnalysisJob, job_id)
    if job is None:
        return
    job.status = JobStatus.FAILED.value
    job.error_message = message[:16_384]
    job.completed_at = datetime.now(timezone.utc)
    db.commit()

# First bytes for common container formats (ISO BMFF / AVI / Matroska).
_MIN_SNIFF = 12


def _allowed_extension(filename: str | None) -> str:
    if not filename or not filename.strip():
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="A filename with a supported extension is required.",
        )
    suffix = Path(filename).suffix.lower()
    if suffix not in settings.ALLOWED_VIDEO_EXTENSIONS:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported file type {suffix!r}. "
                f"Allowed: {', '.join(settings.ALLOWED_VIDEO_EXTENSIONS)}"
            ),
        )
    return suffix


def _looks_like_video_container(header: bytes) -> bool:
    if len(header) < 8:
        return False
    if len(header) >= 8 and header[4:8] == b"ftyp":
        return True
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"AVI ":
        return True
    if header[:4] == b"\x1a\x45\xdf\xa3":
        return True
    return False


async def _stream_upload_to_temp(file: UploadFile, suffix: str) -> Path:
    """
    Write upload to a unique temp file under ``TEMP_UPLOADS_DIR`` with size limits.

    Validates the first bytes look like a video container (defense in depth).
    """
    dest = Path(settings.TEMP_UPLOADS_DIR) / f"{uuid.uuid4().hex}{suffix}"
    dest.parent.mkdir(parents=True, exist_ok=True)

    total = 0
    header = b""
    try:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > settings.MAX_VIDEO_UPLOAD_BYTES:
                raise HTTPException(
                    status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=(
                        f"File exceeds maximum size of "
                        f"{settings.MAX_VIDEO_UPLOAD_BYTES // (1024 * 1024)} MiB."
                    ),
                )
            if len(header) < _MIN_SNIFF:
                need = _MIN_SNIFF - len(header)
                header += chunk[:need]
            with open(dest, "ab") as out:
                out.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise

    if total == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Empty upload.")

    if not _looks_like_video_container(header):
        dest.unlink(missing_ok=True)
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="Content does not match a known video container (invalid or corrupt file).",
        )

    return dest


def _allowed_audio_extension(filename: str | None) -> str:
    if not filename or not filename.strip():
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="A filename with a supported audio extension is required.",
        )
    suffix = Path(filename).suffix.lower()
    if suffix not in settings.ALLOWED_AUDIO_EXTENSIONS:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported file type {suffix!r}. "
                f"Allowed: {', '.join(settings.ALLOWED_AUDIO_EXTENSIONS)}"
            ),
        )
    return suffix


def _looks_like_wav(header: bytes) -> bool:
    return len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE"


def _looks_like_flac(header: bytes) -> bool:
    return len(header) >= 4 and header[:4] == b"fLaC"


async def _read_audio_upload_body(file: UploadFile) -> bytes:
    """Read full upload with size cap; validate magic for WAV/FLAC."""
    header = b""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > settings.MAX_AUDIO_UPLOAD_BYTES:
            raise HTTPException(
                status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=(
                    f"File exceeds maximum size of "
                    f"{settings.MAX_AUDIO_UPLOAD_BYTES // (1024 * 1024)} MiB."
                ),
            )
        if len(header) < _MIN_SNIFF:
            need = _MIN_SNIFF - len(header)
            header += chunk[:need]
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Empty upload.")
    return data


def _validate_audio_magic(suffix: str, header: bytes) -> None:
    if suffix == ".wav" and not _looks_like_wav(header):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="Content does not look like a WAV file (expected RIFF/WAVE header).",
        )
    if suffix == ".flac" and not _looks_like_flac(header):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="Content does not look like a FLAC file (expected fLaC header).",
        )


def _sync_multimodal_predict(
    video_path: Path,
    audio_path: Path,
) -> MultimodalEmotionPredictResponse:
    try:
        data = multimodal_emotion.predict_multimodal(video_path, audio_path)
    except hf_media_classification.HFStackUnavailableError as e:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(e),
        ) from e
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        ) from e
    except Exception as e:
        logger.warning("Multimodal predict failed: %s", e)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Multimodal inference failed due to an internal error.",
        ) from e
    finally:
        video_path.unlink(missing_ok=True)
        audio_path.unlink(missing_ok=True)

    return MultimodalEmotionPredictResponse(**data)


def _sync_classify_video_hf(temp_path: Path) -> VideoHFClassificationResponse:
    """Rule-based multimodal heuristics; always removes ``temp_path``."""
    try:
        payload, meta = simple_multimodal_emotion.classify_video_simple_multimodal(
            temp_path,
            settings.HF_CLASSIFY_MAX_FRAMES,
        )
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        ) from e
    finally:
        temp_path.unlink(missing_ok=True)

    label = str(payload["label"])
    score = float(payload["score"])
    heuristic = {k: float(v) for k, v in payload.items() if k not in ("label", "score")}
    frames_read = int(heuristic.get("frames_sampled", 1))
    results = [HFClassificationResult(label=label, score=score)]
    response_meta = VideoAnalysisMetadata(
        duration=float(meta.duration_seconds),
        num_frames=int(meta.frame_count),
        num_frames_sampled=frames_read,
        fps=float(meta.fps),
        width=int(meta.width),
        height=int(meta.height),
    )
    return VideoHFClassificationResponse(
        type="video",
        frames_analyzed=frames_read,
        predictions=results,
        metadata=response_meta,
        heuristic_features=heuristic,
    )


def _sync_analyze_video(video_path: Path) -> VideoAnalysisPayload:
    """
    Run frame sampling, facial analysis, and audio feature extraction.

    Always deletes ``video_path`` when finished. May delete temporary WAV files.
    """
    wav_path: Path | None = None
    try:
        frames, indices, meta = video_processing.sample_video_frames(
            video_path,
            max_frames=settings.MAX_FRAMES_TO_SAMPLE,
        )
        facial = feature_extraction.extract_facial_features_from_frames(frames, indices)

        audio_block: dict = {"status": "ok"}
        try:
            wav_path = video_processing.extract_audio_wav(
                video_path,
                sample_rate=settings.AUDIO_EXTRACT_SAMPLE_RATE,
                mono=True,
            )
            y, sr = audio_processing.load_wav_mono_resampled(
                str(wav_path),
                settings.AUDIO_EXTRACT_SAMPLE_RATE,
            )
            bundle = audio_processing.build_audio_feature_bundle(
                y,
                sr,
                n_mfcc=settings.MFCC_N_COEFF,
            )
            audio_block.update(bundle)
            audio_block["speech_embedding"] = speech_embedding.extract_speech_embedding(y, sr)
        except RuntimeError as e:
            logger.warning("Audio extraction skipped (MoviePy): %s", e)
            audio_block = {
                "status": "skipped",
                "reason": "audio_extraction_unavailable",
                "detail": str(e),
            }
        except Exception as e:
            logger.warning("Audio extraction or feature extraction failed: %s", e)
            audio_block = {
                "status": "skipped",
                "reason": "audio_processing_failed",
                "detail": str(e),
            }

        response_meta = VideoAnalysisMetadata(
            duration=float(meta.duration_seconds),
            num_frames=int(meta.frame_count),
            num_frames_sampled=len(frames),
            fps=float(meta.fps),
            width=int(meta.width),
            height=int(meta.height),
        )

        aggregated = feature_aggregation.aggregate_video_analysis(facial, audio_block)

        return VideoAnalysisPayload(
            facial_features=facial,
            audio_features=audio_block,
            metadata=response_meta,
            aggregated_features=aggregated,
        )
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Video could not be read: {e}",
        ) from e
    except Exception as e:
        logger.exception("Unexpected analysis failure")
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Analysis failed due to an internal error.",
        ) from e
    finally:
        video_path.unlink(missing_ok=True)
        if wav_path is not None:
            wav_path.unlink(missing_ok=True)


@router.post(
    "/analyze-video",
    response_model=VideoAnalysisResponse,
    summary="Analyze uploaded video (visual + audio features)",
)
async def analyze_video(
    current_user: CurrentUser,
    db: DbSession,
    file: UploadFile = File(..., description="Short video file (e.g. mp4, mov)."),
) -> VideoAnalysisResponse:
    """
    Accept a mobile-recorded video, extract sampled frames and audio features,
    and return facial landmarks/embeddings plus MFCC/pitch/spectral summaries.

    Requires a valid Bearer access token. Creates a ``Video`` and ``AnalysisJob``
    for the authenticated user and stores feature JSON in ``feature_results``.

    Upload bytes are written only under ``TEMP_UPLOADS_DIR`` and deleted after
    analysis; no persistent copy of the media file is kept.
    """
    suffix = _allowed_extension(file.filename)
    # Many mobile clients send application/octet-stream; magic-byte check covers real type.
    if file.content_type:
        ct = file.content_type.lower()
        if ct.startswith("text/") or ct in ("application/json", "application/xml"):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid Content-Type for video upload: {file.content_type!r}.",
            )

    temp_path = await _stream_upload_to_temp(file, suffix)
    size_bytes = temp_path.stat().st_size
    orig_name = (file.filename or "upload.bin").strip() or "upload.bin"
    safe_name = Path(orig_name).name

    video = Video(
        user_id=current_user.id,
        filename=temp_path.name,
        original_filename=safe_name,
        file_path=f"ephemeral:{temp_path.name}",
        file_size=size_bytes,
        mime_type=file.content_type,
    )
    db.add(video)
    db.flush()

    started = datetime.now(timezone.utc)
    job = AnalysisJob(
        user_id=current_user.id,
        video_id=video.id,
        status=JobStatus.PROCESSING.value,
        started_at=started,
    )
    db.add(job)
    db.flush()
    db.commit()

    try:
        payload = await asyncio.to_thread(_sync_analyze_video, temp_path)
    except HTTPException as e:
        detail = e.detail
        msg = detail if isinstance(detail, str) else str(detail)
        _fail_analysis_job(db, job.id, msg)
        raise
    except Exception as e:
        _fail_analysis_job(db, job.id, str(e))
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Analysis failed due to an internal error.",
        ) from e

    v_row = db.get(Video, video.id)
    j_row = db.get(AnalysisJob, job.id)
    if v_row is None or j_row is None:
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Persisted rows missing after analysis.",
        )

    v_row.duration_seconds = float(payload.metadata.duration)
    j_row.status = JobStatus.COMPLETED.value
    j_row.completed_at = datetime.now(timezone.utc)
    db.add(
        FeatureResult(
            job_id=j_row.id,
            visual_features_json=_json_dumps_safe(payload.facial_features),
            audio_features_json=_json_dumps_safe(payload.audio_features),
            multimodal_features_json=_json_dumps_safe(payload.aggregated_features),
            summary_json=_json_dumps_safe({"metadata": payload.metadata.model_dump()}),
        )
    )
    db.commit()

    return VideoAnalysisResponse(
        facial_features=payload.facial_features,
        audio_features=payload.audio_features,
        metadata=payload.metadata,
        aggregated_features=payload.aggregated_features,
        video_id=v_row.id,
        job_id=j_row.id,
    )


@router.post(
    "/analyze-video-hf",
    response_model=VideoHFClassificationResponse,
    summary="Video: rule-based multimodal emotion heuristics (no ML weights)",
)
async def analyze_video_hf(
    current_user: CurrentUser,
    file: UploadFile = File(
        ...,
        description="Video file; first HF_CLASSIFY_MAX_FRAMES frames used for brightness/motion (default 5).",
    ),
) -> VideoHFClassificationResponse:
    """
    Ephemeral pipeline: OpenCV frame brightness and motion, optional MoviePy audio demux,
    then RMS + spectral centroid (SciPy STFT). A single heuristic label is returned
    (no torch/transformers). Does **not** persist library rows or analysis jobs.
    """
    _ = current_user.id
    suffix = _allowed_extension(file.filename)
    if file.content_type:
        ct = file.content_type.lower()
        if ct.startswith("text/") or ct in ("application/json", "application/xml"):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid Content-Type for video upload: {file.content_type!r}.",
            )

    temp_path = await _stream_upload_to_temp(file, suffix)
    return await asyncio.to_thread(_sync_classify_video_hf, temp_path)


@router.post(
    "/analyze-audio",
    response_model=AudioHFClassificationResponse,
    summary="Audio: Hugging Face classification on WAV/FLAC (no MP3 without ffmpeg)",
)
async def analyze_audio_hf(
    current_user: CurrentUser,
    file: UploadFile = File(
        ...,
        description="WAV or FLAC only; first HF_CLASSIFY_MAX_AUDIO_SECONDS seconds (default 5).",
    ),
) -> AudioHFClassificationResponse:
    """
    Load audio with ``torchaudio`` (WAV/FLAC in-memory), classify with the default
    ``audio-classification`` pipeline. MP3 and other formats need ffmpeg backends
    and are not supported here.
    """
    _ = current_user.id
    suffix = _allowed_audio_extension(file.filename)
    if file.content_type:
        ct = file.content_type.lower()
        if ct.startswith("text/") or ct in ("application/json", "application/xml"):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid Content-Type for audio upload: {file.content_type!r}.",
            )

    contents = await _read_audio_upload_body(file)
    _validate_audio_magic(suffix, contents[:_MIN_SNIFF])

    try:
        pred, sample_rate = await asyncio.to_thread(
            hf_media_classification.classify_audio_bytes_hf,
            contents,
            settings.HF_CLASSIFY_MAX_AUDIO_SECONDS,
        )
    except hf_media_classification.HFStackUnavailableError as e:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(e),
        ) from e
    except Exception as e:
        logger.warning("Audio HF classification failed: %s", e)
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="Invalid audio format. Use WAV or FLAC only (no MP3 without ffmpeg).",
        ) from e

    return AudioHFClassificationResponse(
        type="audio",
        sample_rate=sample_rate,
        prediction=HFClassificationResult(label=pred["label"], score=pred["score"]),
    )


@router.post(
    "/multimodal-predict",
    response_model=MultimodalEmotionPredictResponse,
    summary="Multimodal: video + WAV/FLAC → fused emotion class (Wav2Vec2 ER + MobileNetV2)",
)
async def multimodal_predict(
    current_user: CurrentUser,
    video: UploadFile = File(..., description="Video file (same rules as analyze-video-hf)."),
    audio: UploadFile = File(..., description="WAV or FLAC (same rules as analyze-audio)."),
) -> MultimodalEmotionPredictResponse:
    """
    Mirrors a small **multimodal_api**-style pipeline: OpenCV frames → MobileNetV2 pooled features,
    librosa + **superb/wav2vec2-base-superb-er** logits, then a shallow fusion MLP.

    **Multipart field names** are ``video`` and ``audio`` (not ``file``), so frontend ``FormData``
    can match a dedicated predict route.

    Ephemeral: no DB rows. Requires ``requirements-ml.txt`` (torch stack). Fusion head uses random
    weights unless ``MULTIMODAL_FUSION_CHECKPOINT`` points to a trained ``state_dict``.
    """
    _ = current_user.id

    v_suffix = _allowed_extension(video.filename)
    if video.content_type:
        ct = video.content_type.lower()
        if ct.startswith("text/") or ct in ("application/json", "application/xml"):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid Content-Type for video upload: {video.content_type!r}.",
            )

    a_suffix = _allowed_audio_extension(audio.filename)
    if audio.content_type:
        ct = audio.content_type.lower()
        if ct.startswith("text/") or ct in ("application/json", "application/xml"):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid Content-Type for audio upload: {audio.content_type!r}.",
            )

    video_path = await _stream_upload_to_temp(video, v_suffix)
    try:
        audio_body = await _read_audio_upload_body(audio)
        _validate_audio_magic(a_suffix, audio_body[:_MIN_SNIFF])
        audio_path = Path(settings.TEMP_UPLOADS_DIR) / f"{uuid.uuid4().hex}{a_suffix}"
        audio_path.parent.mkdir(parents=True, exist_ok=True)
        audio_path.write_bytes(audio_body)
    except Exception:
        video_path.unlink(missing_ok=True)
        raise

    return await asyncio.to_thread(_sync_multimodal_predict, video_path, audio_path)
