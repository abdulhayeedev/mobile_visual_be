"""
Head pose, gaze proxies, and landmark-based expression descriptors.

Head pose uses OpenCV solvePnP with a canonical 3D face model and MediaPipe landmark
indices. Gaze uses iris centres when ``refine_landmarks`` produced them (indices 468/473).
Expression geometry is a fixed-length vector of scale-normalised distances (FER pipeline
input proxy, not a trained emotion classifier).
"""

from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np

# MediaPipe Face Mesh landmark indices (canonical PnP set).
MP_NOSE_TIP = 1
MP_CHIN = 152
MP_LEFT_EYE_OUTER = 33
MP_RIGHT_EYE_OUTER = 263
MP_MOUTH_LEFT = 61
MP_MOUTH_RIGHT = 291
# Iris (requires refine_landmarks=True).
MP_LEFT_IRIS_CENTER = 468
MP_RIGHT_IRIS_CENTER = 473
MP_LEFT_EYE_INNER = 133
MP_RIGHT_EYE_INNER = 362
# Expression ratios (subset of mesh).
MP_UPPER_LIP = 13
MP_LOWER_LIP = 14
MP_LEFT_BROW_OUTER = 107
MP_RIGHT_BROW_OUTER = 336


def _lm_norm_to_px(lms: list[dict[str, float]], idx: int, w: int, h: int) -> np.ndarray | None:
    if idx >= len(lms):
        return None
    lm = lms[idx]
    return np.array([float(lm["x"]) * w, float(lm["y"]) * h], dtype=np.float64)


def _dist(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.linalg.norm(a - b) + 1e-8)


def compute_head_pose_degrees(
    lms: list[dict[str, float]],
    frame_w: int,
    frame_h: int,
) -> dict[str, float] | None:
    """
    Estimate head orientation (pitch, yaw, roll) in degrees via solvePnP.

    Returns None if landmarks are insufficient (non-MediaPipe fallback).
    """
    need = max(MP_CHIN, MP_RIGHT_EYE_OUTER, MP_MOUTH_RIGHT) + 1
    if len(lms) < need:
        return None

    image_points = []
    for idx in (
        MP_NOSE_TIP,
        MP_CHIN,
        MP_LEFT_EYE_OUTER,
        MP_RIGHT_EYE_OUTER,
        MP_MOUTH_LEFT,
        MP_MOUTH_RIGHT,
    ):
        p = _lm_norm_to_px(lms, idx, frame_w, frame_h)
        if p is None:
            return None
        image_points.append(p)
    image_points = np.array(image_points, dtype=np.float64)

    # Generic 3D face model (mm-scale, relative; only pose direction is meaningful).
    model_points = np.array(
        [
            (0.0, 0.0, 0.0),
            (0.0, -330.0, -65.0),
            (-225.0, 170.0, -135.0),
            (225.0, 170.0, -135.0),
            (-150.0, -150.0, -125.0),
            (150.0, -150.0, -125.0),
        ],
        dtype=np.float64,
    )

    focal_length = float(frame_w)
    center = (frame_w / 2.0, frame_h / 2.0)
    cam_matrix = np.array(
        [
            [focal_length, 0.0, center[0]],
            [0.0, focal_length, center[1]],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    dist = np.zeros((4, 1), dtype=np.float64)

    ok, rvec, tvec = cv2.solvePnP(
        model_points,
        image_points,
        cam_matrix,
        dist,
        flags=cv2.SOLVEPNP_ITERATIVE,
    )
    if not ok:
        return None

    R, _ = cv2.Rodrigues(rvec)
    sy = math.sqrt(R[0, 0] ** 2 + R[1, 0] ** 2)
    singular = sy < 1e-6
    if not singular:
        pitch = math.atan2(R[2, 1], R[2, 2])
        yaw = math.atan2(-R[2, 0], sy)
        roll = math.atan2(R[1, 0], R[0, 0])
    else:
        pitch = math.atan2(-R[1, 2], R[1, 1])
        yaw = math.atan2(-R[2, 0], sy)
        roll = 0.0

    return {
        "pitch_deg": float(math.degrees(pitch)),
        "yaw_deg": float(math.degrees(yaw)),
        "roll_deg": float(math.degrees(roll)),
        "method": "opencv_solvepnp_mediapipe_indices",
    }


def compute_gaze_features(
    lms: list[dict[str, float]],
    frame_w: int,
    frame_h: int,
) -> dict[str, Any] | None:
    """
    Approximate gaze as offset of iris centre from the eye-corner midpoint (2D, degrees).

    Requires refined iris landmarks (length > 473).
    """
    if len(lms) <= MP_RIGHT_IRIS_CENTER:
        return None

    def eye_gaze(inner_idx: int, outer_idx: int, iris_idx: int) -> dict[str, float] | None:
        inner = _lm_norm_to_px(lms, inner_idx, frame_w, frame_h)
        outer = _lm_norm_to_px(lms, outer_idx, frame_w, frame_h)
        iris = _lm_norm_to_px(lms, iris_idx, frame_w, frame_h)
        if inner is None or outer is None or iris is None:
            return None
        mid = (inner + outer) / 2.0
        v = iris - mid
        eye_w = _dist(inner, outer)
        nx = float(v[0] / (eye_w + 1e-6))
        ny = float(v[1] / (eye_w + 1e-6))
        # Small-angle approximation from normalised offset.
        horizontal_deg = float(math.degrees(math.atan2(v[0], eye_w)))
        vertical_deg = float(math.degrees(math.atan2(v[1], eye_w)))
        return {
            "offset_norm_x": nx,
            "offset_norm_y": ny,
            "horizontal_deg": horizontal_deg,
            "vertical_deg": vertical_deg,
        }

    left = eye_gaze(MP_LEFT_EYE_INNER, MP_LEFT_EYE_OUTER, MP_LEFT_IRIS_CENTER)
    right = eye_gaze(MP_RIGHT_EYE_INNER, MP_RIGHT_EYE_OUTER, MP_RIGHT_IRIS_CENTER)
    if left is None and right is None:
        return None
    out: dict[str, Any] = {"method": "iris_vs_eye_midpoint_2d"}
    if left:
        out["left_eye"] = left
    if right:
        out["right_eye"] = right
    return out


def compute_expression_geometry_vector(
    lms: list[dict[str, float]],
    frame_w: int,
    frame_h: int,
) -> dict[str, Any]:
    """
    Fixed-length geometric descriptor for expression-related dynamics (FER-style *input*).

    Values are ratios normalised by inter-pupillary distance for scale invariance.
    With sparse (5-point) landmarks, a shorter vector is returned.
    """
    if len(lms) >= 340:
        def pt(i: int) -> np.ndarray | None:
            return _lm_norm_to_px(lms, i, frame_w, frame_h)

        le, re = pt(MP_LEFT_EYE_OUTER), pt(MP_RIGHT_EYE_OUTER)
        if le is None or re is None:
            return {"dim": 0, "vector": [], "method": "insufficient_points"}
        ipd = _dist(le, re)
        pairs = [
            (MP_MOUTH_LEFT, MP_MOUTH_RIGHT),
            (MP_UPPER_LIP, MP_LOWER_LIP),
            (MP_LEFT_BROW_OUTER, MP_RIGHT_BROW_OUTER),
            (MP_NOSE_TIP, MP_UPPER_LIP),
            (MP_LEFT_EYE_OUTER, MP_LEFT_BROW_OUTER),
            (MP_RIGHT_EYE_OUTER, MP_RIGHT_BROW_OUTER),
            (MP_MOUTH_LEFT, MP_LEFT_EYE_OUTER),
            (MP_MOUTH_RIGHT, MP_RIGHT_EYE_OUTER),
        ]
        ratios: list[float] = []
        for a, b in pairs:
            pa, pb = pt(a), pt(b)
            if pa is None or pb is None:
                ratios.append(0.0)
            else:
                ratios.append(_dist(pa, pb) / ipd)
        vec = np.array(ratios, dtype=np.float64)
        n = np.linalg.norm(vec) + 1e-8
        vec = (vec / n).tolist()
        return {
            "dim": len(vec),
            "vector": vec,
            "method": "landmark_ratio_mediapipe",
        }

    # Heuristic 5-point layout from OpenCV fallback: indices 0..4
    if len(lms) >= 5:
        pts = [_lm_norm_to_px(lms, i, frame_w, frame_h) for i in range(5)]
        if any(x is None for x in pts):
            return {"dim": 0, "vector": [], "method": "insufficient_points"}
        pts = [x for x in pts if x is not None]
        ipd = _dist(pts[0], pts[1])  # left/right eye regions
        ratios = [
            _dist(pts[0], pts[1]) / ipd,
            _dist(pts[2], pts[3]) / ipd,
            _dist(pts[3], pts[4]) / ipd,
            _dist(pts[0], pts[2]) / ipd,
            _dist(pts[1], pts[2]) / ipd,
        ]
        vec = np.array(ratios, dtype=np.float64)
        n = np.linalg.norm(vec) + 1e-8
        return {
            "dim": len((vec / n).tolist()),
            "vector": (vec / n).tolist(),
            "method": "landmark_ratio_heuristic_5pt",
        }

    return {"dim": 0, "vector": [], "method": "insufficient_points"}
