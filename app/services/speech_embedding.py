"""
Compact speech vector from MFCC statistics (no PyTorch).

When you need Wav2Vec2 / deep embeddings, install ``requirements-ml.txt`` and extend this module.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from app.services import audio_processing


def extract_speech_embedding(
    y: np.ndarray,
    sr: int,
    device: Any = None,  # noqa: ARG001
) -> dict[str, Any]:
    """
    L2-normalised MFCC mean vector — small, stable summary without neural models.

    Field name kept as ``speech_embedding`` for API compatibility with clients.
    """
    if y.size == 0:
        return {
            "status": "skipped",
            "reason": "empty_waveform",
            "embedding": [],
            "dim": 0,
        }
    mfcc = audio_processing.compute_mfcc_matrix(y, sr, n_mfcc=13)
    vec = np.mean(mfcc, axis=1).astype(np.float64)
    n = np.linalg.norm(vec) + 1e-8
    vec = (vec / n).astype(float)
    return {
        "status": "ok",
        "embedding": vec.tolist(),
        "dim": int(vec.shape[0]),
        "model": "mfcc_mean_l2norm_lightweight",
    }


# Backwards-compatible name for older imports.
extract_wav2vec2_speech_embedding = extract_speech_embedding
