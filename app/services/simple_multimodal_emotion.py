"""
Lightweight rule-based “emotion” from video brightness/motion + audio energy/centroid.

Uses OpenCV, optional WAV demux via MoviePy, and NumPy/SciPy only (no torch/librosa).
"""

from __future__ import annotations

import logging
from pathlib import Path

import cv2
import numpy as np
from scipy import signal

from app.core.config import settings
from app.services.audio_processing import load_wav_mono_resampled
from app.services.video_processing import VideoMetadata, extract_audio_wav, probe_video_metadata

logger = logging.getLogger(__name__)


def extract_video_brightness_motion(
    video_path: Path,
    max_frames: int,
) -> tuple[float, float, int]:
    """
    Scan up to ``max_frames`` consecutive frames: mean grayscale brightness and
    mean absolute frame-to-frame difference (motion proxy).
    """
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError("Cannot open video")

    brightness_vals: list[float] = []
    motion_scores: list[float] = []
    prev_gray: np.ndarray | None = None
    count = 0

    try:
        while cap.isOpened() and count < max_frames:
            ret, frame = cap.read()
            if not ret:
                break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            brightness_vals.append(float(np.mean(gray)))
            if prev_gray is not None:
                diff = cv2.absdiff(gray, prev_gray)
                motion_scores.append(float(np.mean(diff)))
            prev_gray = gray
            count += 1
    finally:
        cap.release()

    if not brightness_vals:
        raise ValueError("No frames found")

    brightness = float(np.mean(brightness_vals))
    motion = float(np.mean(motion_scores)) if motion_scores else 0.0
    return brightness, motion, count


def _mean_rms_like_librosa(y: np.ndarray, frame_length: int = 2048, hop_length: int = 512) -> float:
    """Mean per-frame RMS of ``y`` (same framing spirit as ``librosa.feature.rms``)."""
    y = np.asarray(y, dtype=np.float64)
    if y.size == 0:
        return 0.0
    rms_vals: list[float] = []
    for start in range(0, len(y), hop_length):
        frame = y[start : start + frame_length]
        if frame.size < frame_length:
            frame = np.pad(frame, (0, frame_length - frame.size))
        rms_vals.append(float(np.sqrt(np.mean(frame**2))))
    return float(np.mean(rms_vals)) if rms_vals else 0.0


def _mean_spectral_centroid_hz(y: np.ndarray, sr: int, n_fft: int = 2048, hop_length: int = 512) -> float:
    """Time-mean spectral centroid in Hz (STFT magnitude, Hann window)."""
    y = np.asarray(y, dtype=np.float64)
    if y.size == 0 or sr <= 0:
        return 0.0
    window = signal.windows.hann(n_fft, sym=False)
    overlap = n_fft - hop_length
    f, _t, z = signal.stft(
        y,
        fs=sr,
        window=window,
        nperseg=n_fft,
        noverlap=overlap,
        boundary=None,
        padded=True,
    )
    mag = np.abs(z) + 1e-10
    freqs = f.reshape(-1, 1)
    sc_per_frame = np.sum(freqs * mag, axis=0) / np.sum(mag, axis=0)
    if sc_per_frame.size == 0:
        return 0.0
    return float(np.mean(sc_per_frame))


def get_simple_audio_features(wav_path: Path) -> tuple[float, float]:
    """Return (rms_energy, mean_spectral_centroid_hz) at 16 kHz mono."""
    y, sr = load_wav_mono_resampled(str(wav_path), 16_000)
    energy = _mean_rms_like_librosa(y)
    pitch = _mean_spectral_centroid_hz(y, sr)
    return energy, pitch


def predict_emotion_rule(
    brightness: float,
    motion: float,
    energy: float,
    pitch: float,
) -> str:
    """Heuristic labels aligned with the reference ``simple_multimodal_api`` thresholds."""
    if energy > 0.05 and motion > 5:
        return "Angry 😡"
    if energy < 0.02 and brightness < 80:
        return "Sad 😢"
    if motion < 2 and energy < 0.03:
        return "Neutral 😐"
    if energy > 0.03 and brightness > 100:
        return "Happy 😃"
    return "Neutral 😐"


def classify_video_simple_multimodal(
    video_path: Path,
    max_frames: int | None = None,
) -> tuple[dict[str, str | float], VideoMetadata]:
    """
    Build one pseudo-classification plus scalar features for the HTTP response.

    Returns ``({"label": str, "score": float, "video_brightness": ..., ...}, metadata)``.
    """
    cap_max = max_frames if max_frames is not None else settings.HF_CLASSIFY_MAX_FRAMES
    meta = probe_video_metadata(video_path)
    brightness, motion, frames_read = extract_video_brightness_motion(video_path, cap_max)

    energy = 0.02
    pitch = 1500.0
    try:
        wav = extract_audio_wav(
            video_path,
            sample_rate=settings.AUDIO_EXTRACT_SAMPLE_RATE,
            mono=True,
        )
        try:
            energy, pitch = get_simple_audio_features(wav)
        finally:
            wav.unlink(missing_ok=True)
    except Exception as e:
        logger.warning("Simple multimodal: audio extraction or features skipped: %s", e)

    label = predict_emotion_rule(brightness, motion, energy, pitch)
    payload: dict[str, str | float] = {
        "label": label,
        "score": 1.0,
        "frames_sampled": float(frames_read),
        "video_brightness": brightness,
        "video_motion": motion,
        "audio_rms_energy": energy,
        "audio_spectral_centroid_hz": pitch,
    }
    return payload, meta


__all__ = [
    "classify_video_simple_multimodal",
    "extract_video_brightness_motion",
    "get_simple_audio_features",
    "predict_emotion_rule",
]
