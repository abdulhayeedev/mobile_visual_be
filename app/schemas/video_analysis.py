"""Pydantic models for video analysis API responses."""

from typing import Any

from pydantic import BaseModel, Field


class VideoAnalysisMetadata(BaseModel):
    """Timing and geometry metadata for the analyzed upload."""

    duration: float = Field(description="Duration in seconds (from container / OpenCV).")
    num_frames: int = Field(description="Total frame count reported by the decoder.")
    num_frames_sampled: int = Field(description="Number of frames actually analyzed.")
    fps: float = Field(description="Frames per second if known, else 0.")
    width: int = Field(description="Frame width in pixels.")
    height: int = Field(description="Frame height in pixels.")


class VideoAnalysisPayload(BaseModel):
    """Feature extraction result before attaching persisted ids."""

    facial_features: dict[str, Any] = Field(
        description="Per-frame faces, landmarks, and embedding vectors.",
    )
    audio_features: dict[str, Any] = Field(
        description="MFCC, pitch, spectral summaries, speech embedding (or skip reason).",
    )
    metadata: VideoAnalysisMetadata
    aggregated_features: dict[str, Any] = Field(
        default_factory=dict,
        description="Pooled face/audio summaries for downstream models.",
    )


class VideoAnalysisResponse(VideoAnalysisPayload):
    """Unified JSON body for POST /analyze-video."""

    video_id: int = Field(description="Persisted library row for this upload (owned by the caller).")
    job_id: int = Field(description="Persisted analysis job id (listed under GET /analysis-jobs).")
