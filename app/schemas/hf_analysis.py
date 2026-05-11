"""Response models for Hugging Face media classification routes."""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.video_analysis import VideoAnalysisMetadata


class HFClassificationResult(BaseModel):
    """Single top-1 label/score from a HF classification pipeline."""

    label: str
    score: float = Field(description="Model confidence for the predicted label.")


class VideoHFClassificationResponse(BaseModel):
    """Ephemeral rule-based multimodal clip summary (brightness, motion, audio RMS, centroid)."""

    type: Literal["video"] = "video"
    frames_analyzed: int
    predictions: list[HFClassificationResult]
    metadata: VideoAnalysisMetadata = Field(
        description="Container / stream geometry from OpenCV (same shape as full video analyse).",
    )
    heuristic_features: dict[str, float] | None = Field(
        default=None,
        description="Scalar features used for the heuristic label (when this route is rule-based).",
    )


class AudioHFClassificationResponse(BaseModel):
    """Ephemeral HF audio-classification on uploaded WAV/FLAC (no MP3 without ffmpeg)."""

    type: Literal["audio"] = "audio"
    sample_rate: int
    prediction: HFClassificationResult


class MultimodalEmotionPredictResponse(BaseModel):
    """Wav2Vec2 ER + MobileNetV2 frame features + fusion MLP (same idea as ``multimodal_api``)."""

    type: Literal["multimodal"] = "multimodal"
    emotion_class: int = Field(description="Argmax over fusion logits.")
    emotion_label: str | None = Field(
        default=None,
        description="Label from Wav2Vec2 id2label for ``emotion_class`` when available.",
    )
    fusion_logits: list[float]
    audio_logits: list[float]
    audio_emotion_class: int = Field(description="Argmax over Wav2Vec2 logits alone.")
    num_video_frames_used: int
    fusion_checkpoint_loaded: bool = Field(
        description="False until a compatible state_dict is loaded via MULTIMODAL_FUSION_CHECKPOINT.",
    )
