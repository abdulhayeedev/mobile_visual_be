"""
Visual feature extraction: OpenCV Haar faces, heuristic landmarks, geometry, simple patch embedding.

No PyTorch or MediaPipe — installs stay lightweight (opencv-python-headless + numpy).
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

from app.services import face_geometry


def _haar_face_detector() -> cv2.CascadeClassifier:
    path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    return cv2.CascadeClassifier(path)


def _estimate_landmarks_from_bbox(
    x: int, y: int, w: int, h: int, frame_w: int, frame_h: int
) -> list[dict[str, float]]:
    def norm(px: float, py: float) -> dict[str, float]:
        return {
            "x": float(px / max(frame_w, 1)),
            "y": float(py / max(frame_h, 1)),
        }

    cx = x + w / 2
    cy = y + h / 2
    return [
        norm(x + 0.35 * w, y + 0.35 * h),
        norm(x + 0.65 * w, y + 0.35 * h),
        norm(cx, y + 0.55 * h),
        norm(x + 0.35 * w, y + 0.72 * h),
        norm(x + 0.65 * w, y + 0.72 * h),
    ]


def _embed_face_crop_opencv(
    frame_bgr: np.ndarray,
    x: int,
    y: int,
    w: int,
    h: int,
    out_side: int = 16,
) -> list[float] | None:
    """Fixed-size grayscale patch, flattened and L2-normalised (no deep model)."""
    h0, w0 = frame_bgr.shape[:2]
    x2 = max(0, min(x, w0 - 1))
    y2 = max(0, min(y, h0 - 1))
    x2b = max(x2 + 1, min(x + w, w0))
    y2b = max(y2 + 1, min(y + h, h0))
    crop = frame_bgr[y2:y2b, x2:x2b]
    if crop.size == 0:
        return None
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    patch = cv2.resize(gray, (out_side, out_side), interpolation=cv2.INTER_AREA)
    vec = patch.astype(np.float64).flatten()
    n = np.linalg.norm(vec) + 1e-8
    return (vec / n).astype(float).tolist()


def _opencv_faces_and_landmarks(
    frame_bgr: np.ndarray,
) -> tuple[list[list[dict[str, float]]], list[tuple[int, int, int, int]]]:
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    det = _haar_face_detector()
    faces = det.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(48, 48))
    h, w = frame_bgr.shape[:2]
    landmarks: list[list[dict[str, float]]] = []
    boxes: list[tuple[int, int, int, int]] = []
    for (fx, fy, fw, fh) in faces:
        boxes.append((int(fx), int(fy), int(fw), int(fh)))
        lms = _estimate_landmarks_from_bbox(int(fx), int(fy), int(fw), int(fh), w, h)
        landmarks.append([{**pt, "z": 0.0} for pt in lms])
    return landmarks, boxes


def extract_facial_features_from_frames(
    frames: list[np.ndarray],
    frame_indices: list[int],
    max_faces_per_frame: int = 4,
    device: Any = None,  # noqa: ARG001 — kept for API compatibility
) -> dict[str, Any]:
    """
    Per-frame Haar detection, heuristic landmarks, head-pose (when solvable), geometry, patch embedding.
    """
    per_frame: list[dict[str, Any]] = []
    total_faces = 0

    for fi, frame in zip(frame_indices, frames):
        lms_list, boxes = _opencv_faces_and_landmarks(frame)
        faces_out: list[dict[str, Any]] = []
        fh, fw = frame.shape[:2]
        for i, (lms, box) in enumerate(zip(lms_list, boxes)):
            if i >= max_faces_per_frame:
                break
            x, y, bw, bh = box
            emb = _embed_face_crop_opencv(frame, x, y, bw, bh)
            head_pose = face_geometry.compute_head_pose_degrees(lms, fw, fh)
            gaze = face_geometry.compute_gaze_features(lms, fw, fh)
            expr_geom = face_geometry.compute_expression_geometry_vector(lms, fw, fh)
            faces_out.append(
                {
                    "landmark_count": len(lms),
                    "landmarks_normalized": lms,
                    "bounding_box": {"x": x, "y": y, "w": bw, "h": bh},
                    "embedding": emb,
                    "embedding_dim": len(emb) if emb else 0,
                    "embedding_model": "opencv_grayscale_16x16_patch_l2",
                    "head_pose_deg": head_pose,
                    "gaze": gaze,
                    "expression_geometry": expr_geom,
                }
            )
            total_faces += 1

        per_frame.append({"frame_index": int(fi), "faces": faces_out})

    return {
        "frames_analyzed": len(frames),
        "total_face_instances": total_faces,
        "landmark_backend": "opencv_haar_bbox_heuristic",
        "per_frame": per_frame,
    }
