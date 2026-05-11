"""
Multimodal emotion-style inference: MobileNetV2 frame pooling + Wav2Vec2 ER logits + fusion MLP.

Models load lazily on first use. Fusion weights are random unless ``MULTIMODAL_FUSION_CHECKPOINT``
points to a ``state_dict`` compatible with ``FusionModel``.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.core.config import settings
from app.services.hf_media_classification import HFStackUnavailableError

logger = logging.getLogger(__name__)

_device: Any = None
_audio_processor: Any = None
_audio_model: Any = None
_vision_model: Any = None
_fusion_model: Any = None
_transform: Any = None
_fusion_checkpoint_loaded: bool = False
_warned_random_fusion: bool = False


def _ensure_stack() -> tuple[Any, Any, Any, Any, Any]:
    global _device, _audio_processor, _audio_model, _vision_model, _fusion_model, _transform
    global _fusion_checkpoint_loaded, _warned_random_fusion

    if _fusion_model is not None:
        return _device, _audio_processor, _audio_model, _vision_model, _fusion_model

    try:
        import librosa
        import torch
        import torch.nn as nn
        import torchvision.transforms as transforms
        from torchvision.models import MobileNet_V2_Weights, mobilenet_v2
        from transformers import Wav2Vec2ForSequenceClassification, Wav2Vec2Processor
    except ImportError as e:
        raise HFStackUnavailableError(
            "Multimodal predict requires the ML stack (torch, torchvision, transformers, librosa); "
            "see requirements-ml.txt."
        ) from e

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    _device = device

    audio_model_name = "superb/wav2vec2-base-superb-er"
    logger.info("Loading Wav2Vec2 ER model %s (first use may download weights).", audio_model_name)
    _audio_processor = Wav2Vec2Processor.from_pretrained(audio_model_name)
    _audio_model = Wav2Vec2ForSequenceClassification.from_pretrained(audio_model_name).to(device)
    _audio_model.eval()

    num_labels = int(getattr(_audio_model.config, "num_labels", 4))

    vm = mobilenet_v2(weights=MobileNet_V2_Weights.DEFAULT).to(device)
    vm.eval()
    _vision_model = vm.features

    class MultimodalFusion(nn.Module):
        """Same layout as the reference ``multimodal_api`` fusion head."""

        def __init__(self, v_dim: int, a_dim: int, num_classes: int) -> None:
            super().__init__()
            self.fc = nn.Sequential(
                nn.Linear(v_dim + a_dim, 256),
                nn.ReLU(),
                nn.Linear(256, num_classes),
            )

        def forward(self, v: Any, a: Any) -> Any:
            x = torch.cat((v, a), dim=1)
            return self.fc(x)

    _fusion_model = MultimodalFusion(v_dim=1280, a_dim=num_labels, num_classes=num_labels).to(device)
    _fusion_model.eval()

    ckpt = (settings.MULTIMODAL_FUSION_CHECKPOINT or "").strip()
    if ckpt:
        p = Path(ckpt)
        if p.is_file():
            try:
                blob = torch.load(p, map_location=device)
                state = blob["state_dict"] if isinstance(blob, dict) and "state_dict" in blob else blob
                _fusion_model.load_state_dict(state, strict=False)
                _fusion_checkpoint_loaded = True
                logger.info("Loaded fusion weights from %s", p)
            except Exception as e:
                logger.warning("Could not load fusion checkpoint %s: %s", p, e)
                _fusion_checkpoint_loaded = False
        else:
            logger.warning("MULTIMODAL_FUSION_CHECKPOINT set but file not found: %s", ckpt)

    if not _fusion_checkpoint_loaded and not _warned_random_fusion:
        logger.warning(
            "Fusion MLP is using random weights (set MULTIMODAL_FUSION_CHECKPOINT to a trained state_dict)."
        )
        _warned_random_fusion = True

    _transform = transforms.Compose(
        [
            transforms.ToPILImage(),
            transforms.Resize((224, 224)),
            transforms.ToTensor(),
        ]
    )

    return _device, _audio_processor, _audio_model, _vision_model, _fusion_model


def extract_frames(video_path: Path, max_frames: int) -> list[Any]:
    cap = cv2.VideoCapture(str(video_path))
    frames: list[Any] = []
    count = 0
    try:
        while cap.isOpened() and count < max_frames:
            ret, frame = cap.read()
            if not ret:
                break
            frames.append(frame)
            count += 1
    finally:
        cap.release()
    return frames


def _get_visual_features(frames: list[Any], device: Any, vision_model: Any, transform: Any) -> Any:
    import torch

    feats: list[Any] = []
    for frame in frames:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = transform(rgb).unsqueeze(0).to(device)
        with torch.no_grad():
            f = vision_model(img)
            f = torch.mean(f, dim=(2, 3))
        feats.append(f)
    if not feats:
        return torch.zeros((1, 1280), device=device)
    return torch.mean(torch.stack(feats), dim=0)


def _get_audio_features(audio_path: Path, device: Any, audio_processor: Any, audio_model: Any) -> Any:
    import librosa
    import torch

    speech, _ = librosa.load(str(audio_path), sr=16000)
    inputs = audio_processor(
        speech,
        sampling_rate=16000,
        return_tensors="pt",
        padding=True,
    )
    inputs = {k: v.to(device) for k, v in inputs.items()}
    with torch.no_grad():
        outputs = audio_model(**inputs)
    return outputs.logits


def _id2label_for_class(audio_model: Any, idx: int) -> str | None:
    raw = getattr(audio_model.config, "id2label", None) or {}
    if not isinstance(raw, dict):
        return None
    return raw.get(str(idx)) or raw.get(idx)


def predict_multimodal(video_path: Path, audio_path: Path) -> dict[str, Any]:
    """
    Run fusion on ``video_path`` + ``audio_path``. Caller deletes paths.

    Returns a dict suitable for ``MultimodalEmotionPredictResponse``.
    """
    import torch

    device, audio_processor, audio_model, vision_model, fusion_model = _ensure_stack()
    assert _transform is not None

    max_frames = max(1, int(settings.MULTIMODAL_MAX_FRAMES))
    frames = extract_frames(video_path, max_frames=max_frames)
    z_v = _get_visual_features(frames, device, vision_model, _transform)
    z_a = _get_audio_features(audio_path, device, audio_processor, audio_model)

    with torch.no_grad():
        output = fusion_model(z_v, z_a)
        pred = int(torch.argmax(output, dim=1).item())
        fusion_logits = output.detach().cpu().numpy().astype(float).flatten().tolist()

    audio_logits = z_a.detach().cpu().numpy().astype(float).flatten().tolist()
    audio_pred = int(np.argmax(z_a.detach().cpu().numpy(), axis=1).item())

    label = _id2label_for_class(audio_model, pred)
    return {
        "emotion_class": pred,
        "emotion_label": label,
        "fusion_logits": fusion_logits,
        "audio_logits": audio_logits,
        "audio_emotion_class": audio_pred,
        "num_video_frames_used": len(frames),
        "fusion_checkpoint_loaded": _fusion_checkpoint_loaded,
    }
