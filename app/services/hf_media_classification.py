"""
Hugging Face audio classification for media uploads.

Torch, torchaudio, and transformers are optional: load lazily so ``requirements.txt``
installs can still import the app; callers get a clear error if extras are missing.
"""

from __future__ import annotations

import io
import logging
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

_audio_pipeline: Any = None


class HFStackUnavailableError(RuntimeError):
    """Raised when torch/transformers/torchaudio are not installed."""


def _ensure_audio_pipeline() -> Any:
    global _audio_pipeline
    if _audio_pipeline is not None:
        return _audio_pipeline
    try:
        from transformers import pipeline
    except ImportError as e:
        raise HFStackUnavailableError(
            "Audio classification requires the ML stack "
            "(e.g. pip install -r requirements-ml.txt and pip install transformers)."
        ) from e
    logger.info("Loading Hugging Face audio-classification pipeline (first use may download weights).")
    _audio_pipeline = pipeline("audio-classification")
    return _audio_pipeline


def _top_prediction(pred: list[dict[str, Any]]) -> dict[str, Any]:
    if not pred:
        return {"label": "unknown", "score": 0.0}
    first = pred[0]
    return {"label": str(first.get("label", "unknown")), "score": float(first.get("score", 0.0))}


def classify_audio_bytes_hf(
    contents: bytes,
    max_seconds: int,
) -> tuple[dict[str, Any], int]:
    """
    Decode WAV/FLAC with torchaudio, take the first ``max_seconds``, classify.

    Returns ``(top_prediction_dict, sample_rate)``.
    """
    try:
        import torch
        import torchaudio
    except ImportError as e:
        raise HFStackUnavailableError(
            "Audio classification requires torch and torchaudio "
            "(see requirements-ml.txt)."
        ) from e

    pipe = _ensure_audio_pipeline()
    waveform, sample_rate = torchaudio.load(io.BytesIO(contents))
    if waveform.shape[0] > 1:
        waveform = torch.mean(waveform, dim=0)
    waveform = waveform.squeeze()
    max_samples = int(sample_rate) * max_seconds
    clipped = waveform[:max_samples]
    audio_np = clipped.detach().cpu().numpy().astype(np.float32, copy=False)
    result = pipe(audio_np)
    return _top_prediction(result), int(sample_rate)
