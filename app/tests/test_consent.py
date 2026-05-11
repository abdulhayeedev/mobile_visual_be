"""Consent policy and registration (uses app database from TestClient lifespan)."""

from fastapi.testclient import TestClient

from app.core.consent_policy import POLICY_VERSION
from app.main import app

client = TestClient(app)


def test_consent_policy() -> None:
    r = client.get("/api/v1/consent/policy")
    assert r.status_code == 200
    data = r.json()
    assert data["version"] == POLICY_VERSION
    assert "full_text" in data


def test_consent_register_wrong_version() -> None:
    r = client.post(
        "/api/v1/consent/register",
        json={
            "participant_email": "test_consent@example.com",
            "participant_name": "Test User",
            "accepted": True,
            "consent_version": "0.0.0",
            "mobile_session_id": "session-test-12345678",
        },
    )
    assert r.status_code == 400


def test_consent_register_ok() -> None:
    sid = "session-reg-ok-abcdef12"
    r = client.post(
        "/api/v1/consent/register",
        json={
            "participant_email": "participant_ok@example.com",
            "participant_name": "Ok User",
            "accepted": True,
            "consent_version": POLICY_VERSION,
            "mobile_session_id": sid,
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["accepted"] is True
    assert data["consent_version"] == POLICY_VERSION
    assert "user_id" in data
    assert "consent_id" in data
