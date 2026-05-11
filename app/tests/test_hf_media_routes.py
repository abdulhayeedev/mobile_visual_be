"""Auth and validation for HF media classification routes (no full ML run)."""

import uuid

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _auth_headers() -> dict[str, str]:
    email = f"hf_{uuid.uuid4().hex[:12]}@example.com"
    r = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "securepass1",
            "full_name": "HF Route Test",
        },
    )
    assert r.status_code == 201
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_analyze_video_hf_requires_auth() -> None:
    r = client.post(
        "/api/v1/analyze-video-hf",
        files={"file": ("clip.mp4", b"x" * 200, "application/octet-stream")},
    )
    assert r.status_code == 403


def test_analyze_video_hf_rejects_bad_extension() -> None:
    r = client.post(
        "/api/v1/analyze-video-hf",
        files={"file": ("clip.txt", b"hello", "application/octet-stream")},
        headers=_auth_headers(),
    )
    assert r.status_code == 400
    assert "unsupported" in r.json()["detail"].lower()


def test_analyze_video_hf_rejects_invalid_container_magic() -> None:
    body = b"0" * 200
    r = client.post(
        "/api/v1/analyze-video-hf",
        files={"file": ("clip.mp4", body, "application/octet-stream")},
        headers=_auth_headers(),
    )
    assert r.status_code == 400
    detail = r.json()["detail"].lower()
    assert "video" in detail or "container" in detail or "match" in detail


def test_analyze_audio_requires_auth() -> None:
    r = client.post(
        "/api/v1/analyze-audio",
        files={"file": ("x.wav", b"RIFF" + b"\x00" * 20, "application/octet-stream")},
    )
    assert r.status_code == 403


def test_analyze_audio_rejects_bad_extension() -> None:
    r = client.post(
        "/api/v1/analyze-audio",
        files={"file": ("x.mp3", b"id3", "application/octet-stream")},
        headers=_auth_headers(),
    )
    assert r.status_code == 400
    assert "unsupported" in r.json()["detail"].lower()


def _minimal_wav_bytes() -> bytes:
    return b"RIFF" + (100).to_bytes(4, "little") + b"WAVE" + b"\x00" * 200


def test_multimodal_predict_requires_auth() -> None:
    r = client.post(
        "/api/v1/multimodal-predict",
        files={
            "video": ("clip.mp4", b"x" * 200, "application/octet-stream"),
            "audio": ("a.wav", _minimal_wav_bytes(), "application/octet-stream"),
        },
    )
    assert r.status_code == 403


def test_multimodal_predict_rejects_bad_video_extension() -> None:
    r = client.post(
        "/api/v1/multimodal-predict",
        files={
            "video": ("clip.txt", b"hello", "application/octet-stream"),
            "audio": ("a.wav", _minimal_wav_bytes(), "application/octet-stream"),
        },
        headers=_auth_headers(),
    )
    assert r.status_code == 400
    assert "unsupported" in r.json()["detail"].lower()


def test_analyze_audio_rejects_bad_wav_magic() -> None:
    r = client.post(
        "/api/v1/analyze-audio",
        files={"file": ("x.wav", b"notwavdata!!", "application/octet-stream")},
        headers=_auth_headers(),
    )
    assert r.status_code == 400
    detail = r.json()["detail"].lower()
    assert "wav" in detail
