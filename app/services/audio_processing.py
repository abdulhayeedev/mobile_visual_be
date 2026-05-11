"""
Audio feature extraction using NumPy + SciPy only (no Librosa / Numba).

MFCCs via STFT, mel filterbank, log-power, and DCT. Pitch from short-time autocorrelation.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
import soundfile as sf
from scipy import signal
from scipy.fft import dct, rfft, rfftfreq

logger = logging.getLogger(__name__)


def load_wav_mono_resampled(path: str, target_sr: int) -> tuple[np.ndarray, int]:
    """Load WAV/FLAC/etc. with soundfile, down/up-sample to ``target_sr`` (mono float32)."""
    y, sr = sf.read(path, dtype="float32", always_2d=False)
    if y.ndim > 1:
        y = np.mean(y, axis=1)
    if sr != target_sr and len(y) > 0:
        n_out = max(1, int(round(len(y) * target_sr / sr)))
        y = signal.resample(y, n_out).astype(np.float32)
        sr = target_sr
    return y.astype(np.float32, copy=False), sr


def _preemphasis(y: np.ndarray, coeff: float = 0.97) -> np.ndarray:
    if y.size < 2:
        return y
    return np.append(y[0], y[1:] - coeff * y[:-1])


def _hz_to_mel(f: np.ndarray | float) -> np.ndarray:
    f = np.asarray(f, dtype=np.float64)
    return 2595.0 * np.log10(1.0 + f / 700.0)


def _mel_to_hz(m: np.ndarray) -> np.ndarray:
    return 700.0 * (10.0 ** (m / 2595.0) - 1.0)


def _mel_filterbank(sr: int, n_fft: int, n_mels: int, fmin: float = 0.0, fmax: float | None = None) -> np.ndarray:
    if fmax is None:
        fmax = float(sr) / 2.0
    n_freqs = n_fft // 2 + 1
    mel_min, mel_max = _hz_to_mel(np.array([fmin, fmax]))
    mels = np.linspace(mel_min, mel_max, n_mels + 2)
    hz = _mel_to_hz(mels)
    bins = np.floor((n_fft + 1) * hz / sr).astype(int)
    bins = np.clip(bins, 0, n_freqs)

    fbank = np.zeros((n_mels, n_freqs), dtype=np.float64)
    for m in range(1, n_mels + 1):
        left, center, right = bins[m - 1], bins[m], bins[m + 1]
        for k in range(left, center):
            fbank[m - 1, k] = (k - left) / max(center - left, 1)
        for k in range(center, right):
            fbank[m - 1, k] = (right - k) / max(right - center, 1)
    enorm = np.maximum(fbank.sum(axis=1, keepdims=True), 1e-10)
    return fbank / enorm


def _frame_audio(y: np.ndarray, frame_len: int, hop: int) -> np.ndarray:
    n = len(y)
    if n < frame_len:
        y = np.pad(y, (0, frame_len - n), mode="constant")
        n = len(y)
    n_frames = max(0, 1 + (n - frame_len) // hop)
    if n_frames == 0:
        return np.zeros((frame_len, 0), dtype=y.dtype)
    out = np.zeros((frame_len, n_frames), dtype=y.dtype)
    for i in range(n_frames):
        start = i * hop
        out[:, i] = y[start : start + frame_len]
    return out


def compute_mfcc_matrix(
    y: np.ndarray,
    sr: int,
    n_mfcc: int = 13,
    n_fft: int = 512,
    hop_length: int = 160,
    n_mels: int = 40,
) -> np.ndarray:
    """Return MFCC matrix (n_mfcc, n_frames)."""
    y = _preemphasis(np.asarray(y, dtype=np.float64))
    if y.size < n_fft:
        y = np.pad(y, (0, n_fft - y.size))

    window = signal.windows.hann(n_fft, sym=False)
    f, t, Z = signal.stft(
        y,
        fs=sr,
        window=window,
        nperseg=n_fft,
        noverlap=n_fft - hop_length,
        boundary=None,
        padded=True,
    )
    power = (np.abs(Z) ** 2).astype(np.float64)
    mel_w = _mel_filterbank(sr, n_fft, n_mels)
    mel_spec = np.maximum(mel_w @ power, 1e-10)
    log_mel = np.log(mel_spec)
    mfcc = dct(log_mel, type=2, axis=0, norm="ortho")[:n_mfcc, :]
    return mfcc


def extract_mfcc_features(
    y: np.ndarray,
    sr: int,
    n_mfcc: int = 13,
) -> dict[str, Any]:
    if y.size == 0:
        return {"shape": [n_mfcc, 0], "mean": [], "std": []}
    mfcc = compute_mfcc_matrix(y, sr, n_mfcc=n_mfcc)
    return {
        "shape": list(mfcc.shape),
        "mean": np.mean(mfcc, axis=1).astype(float).tolist(),
        "std": np.std(mfcc, axis=1).astype(float).tolist(),
    }


def _pitch_frame_autocorr(frame: np.ndarray, sr: int, fmin: float = 80.0, fmax: float = 400.0) -> float | None:
    frame = frame - np.mean(frame)
    if np.max(np.abs(frame)) < 1e-8:
        return None
    corr = signal.correlate(frame, frame, mode="full")
    corr = corr[len(corr) // 2 :]
    lag_min = int(sr / fmax)
    lag_max = int(sr / fmin)
    lag_min = max(1, lag_min)
    lag_max = min(lag_max, len(corr) - 1)
    if lag_max <= lag_min:
        return None
    region = corr[lag_min:lag_max]
    peak = int(np.argmax(region)) + lag_min
    if peak <= 0:
        return None
    return float(sr / peak)


def extract_pitch_features(y: np.ndarray, sr: int, frame_ms: float = 25.0, hop_ms: float = 10.0) -> dict[str, Any]:
    if y.size == 0:
        return {
            "voiced_fraction": 0.0,
            "mean_f0_hz": None,
            "f0_std_hz": None,
            "spectral_flatness_mean": None,
        }

    frame_len = max(256, int(sr * frame_ms / 1000.0))
    hop = max(1, int(sr * hop_ms / 1000.0))
    frames = _frame_audio(np.asarray(y, dtype=np.float64), frame_len, hop)
    if frames.shape[1] == 0:
        return {
            "voiced_fraction": 0.0,
            "mean_f0_hz": None,
            "f0_std_hz": None,
            "spectral_flatness_mean": None,
        }

    f0s: list[float] = []
    flat_vals: list[float] = []
    for i in range(frames.shape[1]):
        fr = frames[:, i]
        p = _pitch_frame_autocorr(fr, sr)
        if p is not None and 50 < p < 500:
            f0s.append(p)
        spec = np.abs(rfft(fr * signal.windows.hann(len(fr), sym=False))) + 1e-10
        gmean = float(np.exp(np.mean(np.log(spec))))
        amean = float(np.mean(spec))
        flat_vals.append(gmean / amean)

    flat_mean = float(np.mean(flat_vals)) if flat_vals else None
    if not f0s:
        return {
            "voiced_fraction": 0.0,
            "mean_f0_hz": None,
            "f0_std_hz": None,
            "spectral_flatness_mean": flat_mean,
        }
    arr = np.array(f0s, dtype=np.float64)
    return {
        "voiced_fraction": float(len(f0s) / max(frames.shape[1], 1)),
        "mean_f0_hz": float(np.mean(arr)),
        "f0_std_hz": float(np.std(arr)),
        "spectral_flatness_mean": flat_mean,
    }


def extract_spectral_features(
    y: np.ndarray,
    sr: int,
    n_fft: int = 512,
    hop_length: int = 160,
) -> dict[str, Any]:
    if y.size == 0:
        return {
            "centroid_hz": {"mean": None, "std": None},
            "bandwidth_hz": {"mean": None, "std": None},
            "rolloff_hz": {"mean": None, "std": None},
            "zcr": {"mean": None, "std": None},
        }

    y64 = np.asarray(y, dtype=np.float64)
    window = signal.windows.hann(n_fft, sym=False)
    _, _, Z = signal.stft(
        y64,
        fs=sr,
        window=window,
        nperseg=n_fft,
        noverlap=n_fft - hop_length,
        boundary=None,
        padded=True,
    )
    mag = np.abs(Z) + 1e-10
    freqs = rfftfreq(n_fft, 1.0 / sr)[: mag.shape[0]]
    centroid = np.sum(freqs[:, None] * mag, axis=0) / np.sum(mag, axis=0)
    bw = np.sqrt(
        np.sum(((freqs[:, None] - centroid) ** 2) * mag, axis=0) / np.sum(mag, axis=0)
    )
    cumsum = np.cumsum(mag, axis=0)
    total = cumsum[-1, :]
    thresh = 0.85 * total
    rolloff_idx = np.argmax(cumsum >= thresh, axis=0)
    rolloff = freqs[np.clip(rolloff_idx, 0, len(freqs) - 1)]

    frame_len = n_fft
    hop = hop_length
    frames = _frame_audio(y64, frame_len, hop)
    zc_list: list[float] = []
    for i in range(frames.shape[1]):
        fr = frames[:, i]
        if len(fr) < 2:
            zc_list.append(0.0)
        else:
            s = np.sign(fr)
            zc_list.append(float(np.sum(s[1:] * s[:-1] < 0)) / float(len(fr) - 1))

    def _ms(x: np.ndarray) -> dict[str, float | None]:
        if x.size == 0:
            return {"mean": None, "std": None}
        return {"mean": float(np.mean(x)), "std": float(np.std(x))}

    return {
        "centroid_hz": _ms(centroid),
        "bandwidth_hz": _ms(bw),
        "rolloff_hz": _ms(rolloff.astype(np.float64)),
        "zcr": _ms(np.array(zc_list, dtype=np.float64)),
    }


def build_audio_feature_bundle(
    y: np.ndarray,
    sr: int,
    n_mfcc: int = 13,
) -> dict[str, Any]:
    if y.ndim > 1:
        y = np.mean(y, axis=1)
    return {
        "mfcc": extract_mfcc_features(y, sr, n_mfcc=n_mfcc),
        "pitch": extract_pitch_features(y, sr),
        "spectral": extract_spectral_features(y, sr),
        "duration_seconds": float(len(y) / max(sr, 1)),
        "sample_rate": int(sr),
    }
