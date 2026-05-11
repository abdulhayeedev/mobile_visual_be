#!/usr/bin/env python3
"""
Generate all standard figures from Hayee analysis JSON.

Supports:
  - POST /api/v1/analyze-video body shape (facial_features, audio_features, metadata, aggregated_features)
  - GET /api/v1/analysis-jobs/{id}?include_results=true shape (visual_features, audio_features, multimodal_features, summary)

Install: pip install -r scripts/requirements-plots.txt

Usage:
  python scripts/plot_analysis_results.py --json path/to/analysis.json --outdir plots_out
  python scripts/plot_analysis_results.py ... --figure-stem myfig   # -> myfig_01.png, myfig_02.png, ...
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def _load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def _normalize_bundle(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Return (facial, audio, aggregated, metadata)."""
    if "facial_features" in raw:
        facial = raw["facial_features"]
        audio = raw["audio_features"]
        agg = raw.get("aggregated_features") or {}
        meta = (raw.get("metadata") or {}) if isinstance(raw.get("metadata"), dict) else {}
        if not meta and isinstance(raw.get("summary"), dict):
            meta = raw["summary"].get("metadata") or {}
        return facial, audio, agg, meta

    facial = raw.get("visual_features") or {}
    audio = raw.get("audio_features") or {}
    agg = raw.get("multimodal_features") or {}
    meta: dict[str, Any] = {}
    if isinstance(raw.get("summary"), dict):
        meta = raw["summary"].get("metadata") or {}
    return facial, audio, agg, meta


def _save(fig: plt.Figure, outdir: Path, name: str) -> Path:
    outdir.mkdir(parents=True, exist_ok=True)
    p = outdir / f"{name}.png"
    fig.savefig(p, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return p


def plot_metadata(meta: dict[str, Any], outdir: Path) -> Path | None:
    if not meta:
        return None
    fig, ax = plt.subplots(figsize=(6, 3.5))
    ax.axis("off")
    lines = [f"{k}: {v}" for k, v in sorted(meta.items())]
    ax.text(0.02, 0.98, "Video metadata", fontsize=12, weight="bold", va="top", transform=ax.transAxes)
    ax.text(0.02, 0.88, "\n".join(lines), fontsize=10, va="top", family="monospace", transform=ax.transAxes)
    return _save(fig, outdir, "01_metadata")


def plot_faces_per_frame(facial: dict[str, Any], outdir: Path) -> Path | None:
    per = facial.get("per_frame") or []
    if not per:
        return None
    xs: list[int] = []
    ys: list[int] = []
    for fr in per:
        xs.append(int(fr.get("frame_index", 0)))
        ys.append(len(fr.get("faces") or []))
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar(xs, ys, width=max(1, (max(xs) - min(xs) + 1) / max(len(xs), 1) * 0.6) if xs else 1, align="center")
    ax.set_xlabel("Frame index (sampled)")
    ax.set_ylabel("Face count")
    ax.set_title("Detected faces per sampled frame")
    ax.grid(True, axis="y", alpha=0.3)
    return _save(fig, outdir, "02_faces_per_frame")


def _first_face_per_frame(per: list[dict[str, Any]]) -> list[tuple[int, dict[str, Any]]]:
    out: list[tuple[int, dict[str, Any]]] = []
    for fr in per:
        faces = fr.get("faces") or []
        if not faces:
            continue
        out.append((int(fr.get("frame_index", 0)), faces[0]))
    return out


def plot_head_pose_series(facial: dict[str, Any], outdir: Path) -> Path | None:
    series = _first_face_per_frame(facial.get("per_frame") or [])
    pitch, yaw, roll, idx = [], [], [], []
    for fi, face in series:
        hp = face.get("head_pose_deg")
        if not isinstance(hp, dict):
            continue
        if hp.get("pitch_deg") is None and hp.get("yaw_deg") is None:
            continue
        idx.append(fi)
        pitch.append(float(hp["pitch_deg"]) if hp.get("pitch_deg") is not None else math.nan)
        yaw.append(float(hp["yaw_deg"]) if hp.get("yaw_deg") is not None else math.nan)
        roll.append(float(hp["roll_deg"]) if hp.get("roll_deg") is not None else math.nan)
    if not idx:
        return None
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(idx, pitch, label="pitch", marker="o", ms=3)
    ax.plot(idx, yaw, label="yaw", marker="o", ms=3)
    ax.plot(idx, roll, label="roll", marker="o", ms=3)
    ax.set_xlabel("Frame index")
    ax.set_ylabel("Degrees")
    ax.set_title("Head pose (first face per frame)")
    ax.legend()
    ax.grid(True, alpha=0.3)
    return _save(fig, outdir, "03_head_pose_series")


def plot_expression_geometry(facial: dict[str, Any], outdir: Path) -> Path | None:
    series = _first_face_per_frame(facial.get("per_frame") or [])
    if not series:
        return None
    norms: list[float] = []
    idx: list[int] = []
    last_vec: list[float] = []
    for fi, face in series:
        eg = face.get("expression_geometry") or {}
        v = eg.get("vector")
        if not isinstance(v, list) or not v:
            continue
        arr = np.array([float(x) for x in v], dtype=np.float64)
        norms.append(float(np.linalg.norm(arr)))
        idx.append(fi)
        last_vec = [float(x) for x in v]
    fig, (ax0, ax1) = plt.subplots(2, 1, figsize=(8, 6), gridspec_kw={"height_ratios": [1, 1.2]})
    if idx:
        ax0.plot(idx, norms, marker="o", ms=3, color="C0")
        ax0.set_ylabel("||expression vector||")
        ax0.set_title("Expression geometry magnitude (first face)")
        ax0.grid(True, alpha=0.3)
    else:
        ax0.text(0.5, 0.5, "No expression_geometry vectors", ha="center", va="center", transform=ax0.transAxes)

    if last_vec:
        x = np.arange(len(last_vec))
        ax1.bar(x, last_vec, color="C2")
        ax1.set_xlabel("Component index")
        ax1.set_ylabel("Value (last frame with data)")
        ax1.set_title("Expression geometry — last available frame")
    else:
        ax1.text(0.5, 0.5, "No vector components", ha="center", va="center", transform=ax1.transAxes)
    plt.tight_layout()
    path = outdir / "04_expression_geometry.png"
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_landmark_trajectory(facial: dict[str, Any], outdir: Path) -> Path | None:
    """Plot normalized (x,y) of landmark index 2 (nose proxy in 5-point layout) for first face."""
    xs, ys, idx = [], [], []
    for fr in facial.get("per_frame") or []:
        faces = fr.get("faces") or []
        if not faces:
            continue
        lms = faces[0].get("landmarks_normalized") or []
        if len(lms) < 3:
            continue
        nose = lms[2]
        xs.append(float(nose.get("x", 0)))
        ys.append(float(nose.get("y", 0)))
        idx.append(int(fr.get("frame_index", 0)))
    if len(xs) < 2:
        return None
    fig, ax = plt.subplots(figsize=(5, 5))
    ax.plot(xs, ys, "-o", ms=4, lw=1)
    for i, t in enumerate(idx):
        if i % max(1, len(idx) // 8) == 0 or i == len(idx) - 1:
            ax.annotate(str(t), (xs[i], ys[i]), fontsize=7, alpha=0.8)
    ax.set_xlabel("Landmark x (norm)")
    ax.set_ylabel("Landmark y (norm)")
    ax.set_title("Nose landmark trajectory (first face)")
    ax.set_aspect("equal", adjustable="box")
    ax.invert_yaxis()
    ax.grid(True, alpha=0.3)
    return _save(fig, outdir, "05_landmark_trajectory_nose")


def plot_face_embedding_dims(facial: dict[str, Any], outdir: Path, max_dims: int = 48) -> Path | None:
    series = _first_face_per_frame(facial.get("per_frame") or [])
    if not series:
        return None
    mat: list[list[float]] = []
    idx: list[int] = []
    for fi, face in series:
        emb = face.get("embedding")
        if not isinstance(emb, list) or not emb:
            continue
        mat.append([float(x) for x in emb[:max_dims]])
        idx.append(fi)
    if not mat:
        return None
    z = np.array(mat, dtype=np.float64)
    fig, ax = plt.subplots(figsize=(9, 4))
    im = ax.imshow(z.T, aspect="auto", interpolation="nearest", cmap="viridis")
    ax.set_xlabel("Sampled frame (row)")
    ax.set_ylabel("Embedding dimension")
    ax.set_xticks(range(len(idx)))
    ax.set_xticklabels([str(i) for i in idx], rotation=45, ha="right", fontsize=8)
    ax.set_title(f"Face patch embedding (first {z.shape[1]} dims)")
    plt.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    return _save(fig, outdir, "06_face_embedding_heatmap")


def plot_mfcc_bars(audio: dict[str, Any], outdir: Path) -> Path | None:
    mfcc = audio.get("mfcc") or {}
    mean = mfcc.get("mean")
    std = mfcc.get("std")
    if not isinstance(mean, list) or not mean:
        return None
    m = np.array(mean, dtype=np.float64)
    s = np.array(std, dtype=np.float64) if isinstance(std, list) and len(std) == len(m) else np.zeros_like(m)
    x = np.arange(len(m))
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar(x, m, yerr=s, capsize=3, color="steelblue", ecolor="gray")
    ax.set_xlabel("MFCC coefficient index")
    ax.set_ylabel("Value")
    ax.set_title("MFCC mean ± std (time-aggregated)")
    ax.grid(True, axis="y", alpha=0.3)
    return _save(fig, outdir, "07_mfcc_mean_std")


def plot_spectral_summary(audio: dict[str, Any], outdir: Path) -> Path | None:
    spec = audio.get("spectral")
    if not isinstance(spec, dict):
        return None
    names: list[str] = []
    means: list[float] = []
    for key in ("centroid_hz", "bandwidth_hz", "rolloff_hz", "zcr"):
        block = spec.get(key)
        if isinstance(block, dict) and block.get("mean") is not None:
            names.append(key.replace("_", " "))
            means.append(float(block["mean"]))
    if not means:
        return None
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.bar(names, means, color="seagreen")
    ax.set_ylabel("Mean (per feature units)")
    ax.set_title("Spectral summary means")
    plt.xticks(rotation=20, ha="right")
    ax.grid(True, axis="y", alpha=0.3)
    return _save(fig, outdir, "08_spectral_means")


def plot_pitch_panel(audio: dict[str, Any], outdir: Path) -> Path | None:
    pitch = audio.get("pitch")
    if not isinstance(pitch, dict):
        return None
    labels = ["voiced_fraction", "mean_f0_hz", "f0_std_hz", "spectral_flatness_mean"]
    disp: list[str] = []
    for lb in labels:
        v = pitch.get(lb)
        if v is None:
            disp.append("n/a")
        else:
            disp.append(f"{float(v):.4g}")
    fig, ax = plt.subplots(figsize=(6, 3.5))
    ax.axis("off")
    rows = [f"{lb}: {d}" for lb, d in zip(labels, disp)]
    ax.text(0.02, 0.98, "Pitch / voicing", fontsize=12, weight="bold", va="top", transform=ax.transAxes)
    ax.text(0.02, 0.82, "\n".join(rows), fontsize=10, va="top", family="monospace", transform=ax.transAxes)
    ax.text(0.02, 0.35, f"audio.status: {audio.get('status', 'n/a')}", fontsize=9, transform=ax.transAxes)
    return _save(fig, outdir, "09_pitch_summary")


def plot_aggregated(agg: dict[str, Any], outdir: Path, max_dims: int = 32) -> Path | None:
    if not agg:
        return None
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    pooled = agg.get("face_appearance_embedding_pooled") or {}
    mean = pooled.get("mean")
    if isinstance(mean, list) and mean:
        m = np.array(mean[:max_dims], dtype=np.float64)
        axes[0].bar(np.arange(len(m)), m, color="slateblue")
        axes[0].set_title(f"Pooled face embedding mean (first {len(m)} dims)")
        axes[0].set_xlabel("Dimension")
    else:
        axes[0].text(0.5, 0.5, "No pooled embedding", ha="center", va="center", transform=axes[0].transAxes)

    hp = agg.get("head_pose_mean_deg") or {}
    if isinstance(hp, dict) and any(hp.get(k) is not None for k in ("pitch", "yaw", "roll")):
        keys = ["pitch", "yaw", "roll"]
        vals = [float(hp[k]) if hp.get(k) is not None else 0.0 for k in keys]
        mask = [hp.get(k) is not None for k in keys]
        kk = [k for k, ok in zip(keys, mask) if ok]
        vv = [v for v, ok in zip(vals, mask) if ok]
        axes[1].bar(kk, vv, color="coral")
        axes[1].set_ylabel("Degrees")
        axes[1].set_title("Mean head pose (pooled)")
    else:
        axes[1].text(0.5, 0.5, "No head pose aggregate", ha="center", va="center", transform=axes[1].transAxes)
    plt.tight_layout()
    path = outdir / "10_aggregated_face_and_pose.png"
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_hf_video_response(raw: dict[str, Any], outdir: Path) -> list[Path]:
    """Ephemeral analyze-video-hf response."""
    paths: list[Path] = []
    if raw.get("type") != "video":
        return paths
    heur = raw.get("heuristic_features")
    if isinstance(heur, dict) and heur:
        names = list(heur.keys())
        vals = [float(heur[k]) for k in names]
        fig, ax = plt.subplots(figsize=(8, 4))
        ax.barh(names, vals, color="teal")
        ax.set_title("Heuristic multimodal features (HF video route)")
        paths.append(_save(fig, outdir, "hf_video_heuristics"))
    preds = raw.get("predictions") or []
    if preds:
        labels = [str(p.get("label", "?")) for p in preds]
        scores = [float(p.get("score", 0)) for p in preds]
        fig, ax = plt.subplots(figsize=(6, 3))
        ax.barh(labels, scores, color="orange")
        ax.set_xlim(0, 1.05)
        ax.set_title("Predictions (rule-based)")
        paths.append(_save(fig, outdir, "hf_video_predictions"))
    return paths


def plot_hf_audio_response(raw: dict[str, Any], outdir: Path) -> list[Path]:
    paths: list[Path] = []
    if raw.get("type") != "audio":
        return paths
    pred = raw.get("prediction") or {}
    label = str(pred.get("label", "?"))
    score = float(pred.get("score", 0))
    fig, ax = plt.subplots(figsize=(5, 3))
    ax.barh([label], [score], color="purple")
    ax.set_xlim(0, 1.05)
    ax.set_title("Audio HF classification")
    paths.append(_save(fig, outdir, "hf_audio_prediction"))
    return paths


def plot_multimodal_response(raw: dict[str, Any], outdir: Path) -> list[Path]:
    paths: list[Path] = []
    if raw.get("type") != "multimodal":
        return paths
    fusion = raw.get("fusion_logits")
    audio = raw.get("audio_logits")
    if isinstance(fusion, list) and fusion:
        x = np.arange(len(fusion))
        fig, ax = plt.subplots(figsize=(8, 4))
        ax.bar(x, np.array(fusion, dtype=np.float64), color="navy", alpha=0.85)
        ax.set_xlabel("Class index")
        ax.set_ylabel("Logit")
        title = f"Fusion logits — pred: {raw.get('emotion_label', raw.get('emotion_class'))}"
        ax.set_title(title)
        paths.append(_save(fig, outdir, "mm_fusion_logits"))
    if isinstance(audio, list) and audio:
        x = np.arange(len(audio))
        fig, ax = plt.subplots(figsize=(8, 4))
        ax.bar(x, np.array(audio, dtype=np.float64), color="darkgreen", alpha=0.85)
        ax.set_xlabel("Class index")
        ax.set_ylabel("Logit")
        ax.set_title("Audio-only logits (Wav2Vec2 branch)")
        paths.append(_save(fig, outdir, "mm_audio_logits"))
    return paths


def generate_all_plots(data: dict[str, Any], outdir: Path) -> list[str]:
    """Write every applicable figure; return list of written relative paths."""
    written: list[str] = []
    outdir = outdir.resolve()

    # Standalone HF / multimodal JSON (whole file is one response)
    for fn in (plot_hf_video_response, plot_hf_audio_response, plot_multimodal_response):
        for p in fn(data, outdir):
            written.append(str(p.relative_to(outdir)))

    facial, audio, agg, meta = _normalize_bundle(data)

    for plot_fn, args in (
        (plot_metadata, (meta, outdir)),
        (plot_faces_per_frame, (facial, outdir)),
        (plot_head_pose_series, (facial, outdir)),
        (plot_expression_geometry, (facial, outdir)),
        (plot_landmark_trajectory, (facial, outdir)),
        (plot_face_embedding_dims, (facial, outdir)),
        (plot_mfcc_bars, (audio, outdir)),
        (plot_spectral_summary, (audio, outdir)),
        (plot_pitch_panel, (audio, outdir)),
        (plot_aggregated, (agg, outdir)),
    ):
        path = plot_fn(*args)
        if path is not None:
            written.append(str(path.relative_to(outdir)))

    return written


def main() -> int:
    ap = argparse.ArgumentParser(description="Plot Hayee analysis JSON.")
    ap.add_argument("--json", type=Path, required=True, help="Path to analysis JSON file.")
    ap.add_argument("--outdir", type=Path, default=Path("plots_out"), help="Output directory for PNGs.")
    args = ap.parse_args()
    if not args.json.is_file():
        print(f"File not found: {args.json}", file=sys.stderr)
        return 1
    data = _load_json(args.json)
    written = generate_all_plots(data, args.outdir)
    manifest = args.outdir / "plots_manifest.txt"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        "\n".join(sorted(written)) + ("\n" if written else "(no figures — check JSON keys / empty features)\n"),
        encoding="utf-8",
    )
    print(f"Wrote {len(written)} figure(s) to {args.outdir.resolve()}")
    print(f"Manifest: {manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
