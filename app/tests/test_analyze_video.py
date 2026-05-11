"""Validation tests for POST /api/v1/analyze-video (no full ML pipeline)."""

import uuid

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _auth_headers() -> dict[str, str]:
    email = f"analyze_{uuid.uuid4().hex[:12]}@example.com"
    r = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "securepass1",
            "full_name": "Analyze Test",
        },
    )
    assert r.status_code == 201
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_analyze_requires_auth() -> None:
    response = client.post(
        "/api/v1/analyze-video",
        files={"file": ("clip.txt", b"hello", "application/octet-stream")},
    )
    assert response.status_code == 403


def test_analyze_rejects_wrong_extension() -> None:
    response = client.post(
        "/api/v1/analyze-video",
        files={"file": ("clip.txt", b"hello", "application/octet-stream")},
        headers=_auth_headers(),
    )
    assert response.status_code == 400
    detail = response.json()["detail"].lower()
    assert "unsupported" in detail or ".txt" in detail


def test_analyze_rejects_invalid_container_magic() -> None:
    body = b"0" * 200  # large enough to pass empty check, wrong magic
    response = client.post(
        "/api/v1/analyze-video",
        files={"file": ("clip.mp4", body, "application/octet-stream")},
        headers=_auth_headers(),
    )
    assert response.status_code == 400
    detail = response.json()["detail"].lower()
    assert "video" in detail or "container" in detail or "match" in detail
