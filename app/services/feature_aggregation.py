"""
Cross-frame and cross-modal feature aggregation for downstream classifiers.

Pools appearance embeddings and geometric descriptors where multiple faces/frames exist.
"""

from __future__ import annotations

from typing import Any

import numpy as np


def aggregate_video_analysis(
    facial_features: dict[str, Any],
    audio_features: dict[str, Any],
) -> dict[str, Any]:
    """
    Build a compact summary: mean/std of face embeddings, mean head pose, speech embedding echo.

    Args:
        facial_features: Output of :func:`feature_extraction.extract_facial_features_from_frames`.
        audio_features: Output block from the analyze pipeline (may include Wav2Vec2).

    Returns:
        JSON-serialisable ``aggregated_features`` object for the API.
    """
    embeddings: list[list[float]] = []
    expr_vecs: list[list[float]] = []
    pitches: list[float] = []
    yaws: list[float] = []
    rolls: list[float] = []

    for fr in facial_features.get("per_frame", []):
        for face in fr.get("faces", []):
            emb = face.get("embedding")
            if isinstance(emb, list) and len(emb) > 0:
                embeddings.append([float(x) for x in emb])
            eg = face.get("expression_geometry") or {}
            v = eg.get("vector")
            if isinstance(v, list) and len(v) > 0:
                expr_vecs.append([float(x) for x in v])
            hp = face.get("head_pose_deg")
            if isinstance(hp, dict):
                if hp.get("yaw_deg") is not None:
                    yaws.append(float(hp["yaw_deg"]))
                if hp.get("roll_deg") is not None:
                    rolls.append(float(hp["roll_deg"]))
                if hp.get("pitch_deg") is not None:
                    pitches.append(float(hp["pitch_deg"]))

    def _mean_std_matrix(rows: list[list[float]]) -> dict[str, Any]:
        if not rows:
            return {"count": 0, "mean": [], "std": []}
        m = np.array(rows, dtype=np.float64)
        return {
            "count": int(m.shape[0]),
            "mean": np.mean(m, axis=0).astype(float).tolist(),
            "std": np.std(m, axis=0).astype(float).tolist(),
        }

    def _mean_scalar(vals: list[float]) -> float | None:
        if not vals:
            return None
        return float(np.mean(np.array(vals, dtype=np.float64)))

    out: dict[str, Any] = {
        "face_appearance_embedding_pooled": _mean_std_matrix(embeddings),
        "expression_geometry_pooled": _mean_std_matrix(expr_vecs),
        "head_pose_mean_deg": {
            "pitch": _mean_scalar(pitches),
            "yaw": _mean_scalar(yaws),
            "roll": _mean_scalar(rolls),
        },
        "audio": {},
    }

    if audio_features.get("status") == "ok":
        out["audio"]["mfcc_mean"] = (audio_features.get("mfcc") or {}).get("mean")
        out["audio"]["pitch_mean_f0_hz"] = (audio_features.get("pitch") or {}).get("mean_f0_hz")
        sp = audio_features.get("speech_embedding") or {}
        if sp.get("status") == "ok" and sp.get("embedding"):
            out["audio"]["speech_embedding_dim"] = sp.get("dim")
            out["audio"]["speech_embedding_model"] = sp.get("model")
        else:
            out["audio"]["speech_embedding"] = sp
    else:
        out["audio"]["status"] = audio_features.get("status")
        out["audio"]["reason"] = audio_features.get("reason")

    return out
