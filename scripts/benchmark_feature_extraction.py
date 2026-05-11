#!/usr/bin/env python3
"""
Offline batch feature extraction for benchmark clips (e.g. RAVDESS / CREMA-D folders).

Usage (from repository root, with venv activated)::

    python scripts/benchmark_feature_extraction.py /path/to/video_folder --limit 10

Outputs one JSON object per line to stdout (facial summary counts + audio status).
Does not upload to any API; uses the same service modules as production.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Allow ``python scripts/benchmark_feature_extraction.py`` without PYTHONPATH.
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.core.config import settings  # noqa: E402
from app.services import (  # noqa: E402
    audio_processing,
    feature_aggregation,
    feature_extraction,
    speech_embedding,
    video_processing,
)

VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv"}


def main() -> None:
    p = argparse.ArgumentParser(description="Batch local feature extraction for evaluation.")
    p.add_argument("folder", type=Path, help="Directory containing video files.")
    p.add_argument("--limit", type=int, default=0, help="Max files (0 = no limit).")
    args = p.parse_args()
    folder: Path = args.folder
    if not folder.is_dir():
        print(json.dumps({"error": "not_a_directory", "path": str(folder)}))
        sys.exit(1)

    paths = sorted(
        f for f in folder.rglob("*") if f.is_file() and f.suffix.lower() in VIDEO_SUFFIXES
    )
    if args.limit > 0:
        paths = paths[: args.limit]

    for vp in paths:
        row: dict = {"path": str(vp)}
        try:
            frames, indices, meta = video_processing.sample_video_frames(
                vp,
                max_frames=settings.MAX_FRAMES_TO_SAMPLE,
            )
            facial = feature_extraction.extract_facial_features_from_frames(frames, indices)
            row["facial"] = {
                "frames_analyzed": facial["frames_analyzed"],
                "total_face_instances": facial["total_face_instances"],
                "landmark_backend": facial["landmark_backend"],
            }
            audio_block: dict = {"status": "ok"}
            try:
                wav = video_processing.extract_audio_wav(
                    vp,
                    sample_rate=settings.AUDIO_EXTRACT_SAMPLE_RATE,
                    mono=True,
                )
                try:
                    y, sr = audio_processing.load_wav_mono_resampled(
                        str(wav),
                        settings.AUDIO_EXTRACT_SAMPLE_RATE,
                    )
                    audio_block.update(
                        audio_processing.build_audio_feature_bundle(
                            y,
                            sr,
                            n_mfcc=settings.MFCC_N_COEFF,
                        )
                    )
                    audio_block["speech_embedding"] = speech_embedding.extract_speech_embedding(y, sr)
                finally:
                    wav.unlink(missing_ok=True)
            except Exception as e:
                audio_block = {"status": "skipped", "reason": str(e)}
            row["audio_status"] = audio_block.get("status")
            row["aggregated"] = feature_aggregation.aggregate_video_analysis(facial, audio_block)
            row["metadata"] = {
                "duration": meta.duration_seconds,
                "num_frames": meta.frame_count,
            }
        except Exception as e:
            row["error"] = str(e)
        print(json.dumps(row, default=str))


if __name__ == "__main__":
    main()
