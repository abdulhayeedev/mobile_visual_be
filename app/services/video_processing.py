"""
Video I/O: frame sampling and audio extraction for analysis pipelines.

Uses OpenCV for frames and MoviePy (FFmpeg via ``imageio-ffmpeg``) to decode audio
to temporary WAV. A system ``ffmpeg`` binary is not required for audio extraction.
"""

from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class VideoMetadata:
    """Basic video stream metadata from OpenCV."""

    duration_seconds: float
    frame_count: int
    fps: float
    width: int
    height: int


def probe_video_metadata(video_path: Path) -> VideoMetadata:
    """
    Read duration, frame count, FPS, and resolution using OpenCV.

    Args:
        video_path: Path to a readable video file.

    Returns:
        VideoMetadata with best-effort values (fps may be 0 for some files).
    """
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Cannot open video: {video_path}")

    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        if fps > 0 and frame_count > 0:
            duration_seconds = frame_count / fps
        else:
            duration_seconds = 0.0
        return VideoMetadata(
            duration_seconds=float(duration_seconds),
            frame_count=frame_count,
            fps=float(fps),
            width=width,
            height=height,
        )
    finally:
        cap.release()


def sample_video_frames(
    video_path: Path,
    max_frames: int,
) -> tuple[list[np.ndarray], list[int], VideoMetadata]:
    """
    Uniformly sample up to ``max_frames`` BGR frames from the video.

    Args:
        video_path: Input video path.
        max_frames: Upper bound on the number of frames returned.

    Returns:
        Tuple of (frames as BGR uint8 arrays, original frame indices, metadata).
    """
    meta = probe_video_metadata(video_path)
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Cannot open video: {video_path}")

    try:
        total = meta.frame_count
        if total <= 0 or max_frames <= 0:
            return [], [], meta

        if total <= max_frames:
            indices = list(range(total))
        else:
            step = (total - 1) / (max_frames - 1)
            indices = [int(round(i * step)) for i in range(max_frames)]
            indices = sorted(set(indices))

        frames: list[np.ndarray] = []
        used_indices: list[int] = []
        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frame = cap.read()
            if ok and frame is not None:
                frames.append(frame)
                used_indices.append(idx)
        return frames, used_indices, meta
    finally:
        cap.release()


def extract_audio_wav(
    video_path: Path,
    sample_rate: int = 16_000,
    mono: bool = True,
) -> Path:
    """
    Demux and decode audio to a temporary 16-bit PCM WAV file using MoviePy.

    Args:
        video_path: Source video.
        sample_rate: Target sample rate (Hz).
        mono: If True, downmix to mono.

    Returns:
        Path to a temporary ``.wav`` file. Caller must delete when done.

    Raises:
        RuntimeError: If there is no audio track, MoviePy/FFmpeg fails, or output is empty.
    """
    try:
        from moviepy import VideoFileClip
    except ImportError as e:
        raise RuntimeError(
            "MoviePy is not installed; add it to the environment (see requirements.txt)."
        ) from e

    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    out_path = Path(tmp.name)
    tmp.close()

    clip = None
    try:
        clip = VideoFileClip(str(video_path))
        if clip.audio is None:
            out_path.unlink(missing_ok=True)
            raise RuntimeError("No audio track in video")

        ffmpeg_params = ["-ac", "1"] if mono else ["-ac", "2"]
        clip.audio.write_audiofile(
            str(out_path),
            fps=sample_rate,
            nbytes=2,
            codec="pcm_s16le",
            ffmpeg_params=ffmpeg_params,
            logger=None,
        )
    except Exception as e:
        out_path.unlink(missing_ok=True)
        logger.warning("MoviePy audio extract failed: %s", e)
        raise RuntimeError(f"Audio extraction failed: {e}") from e
    finally:
        if clip is not None:
            clip.close()

    if not out_path.exists() or out_path.stat().st_size == 0:
        out_path.unlink(missing_ok=True)
        raise RuntimeError("Audio extraction produced no output (missing audio track?)")

    return out_path
