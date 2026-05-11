"""GET /api/v1/videos, /analysis-jobs, and nested job lists."""

from __future__ import annotations

import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.constants import JobStatus
from app.core.database import SessionLocal
from app.core.jwt_tokens import create_access_token
from app.core.security import hash_password
from app.main import app
from app.models.analysis_job import AnalysisJob
from app.models.feature_result import FeatureResult
from app.models.user import User
from app.models.video import Video


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as c:
        yield c


def _auth_headers(user_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def test_list_videos_requires_auth(client: TestClient) -> None:
    assert client.get("/api/v1/videos").status_code == 403


@pytest.fixture
def library_seed() -> tuple[int, int, int]:
    """Returns (user_id, video_id, completed_job_id)."""
    db = SessionLocal()
    try:
        u = User(
            email=f"library_{uuid.uuid4().hex[:16]}@example.com",
            full_name="Library API Test",
            hashed_password=hash_password("x"),
            is_active=True,
        )
        db.add(u)
        db.flush()
        v = Video(
            user_id=u.id,
            filename="clip.mp4",
            original_filename="interview_clip_01.mp4",
            file_path="/tmp/unit-test/clip.mp4",
            file_size=44354765,
            duration_seconds=154.0,
            mime_type="video/mp4",
        )
        db.add(v)
        db.flush()
        j_old = AnalysisJob(
            user_id=u.id,
            video_id=v.id,
            status=JobStatus.COMPLETED.value,
            analysis_type="full",
        )
        j_new = AnalysisJob(
            user_id=u.id,
            video_id=v.id,
            status=JobStatus.PROCESSING.value,
            analysis_type="full",
        )
        db.add_all([j_old, j_new])
        db.flush()
        db.add(
            FeatureResult(
                job_id=j_old.id,
                summary_json=json.dumps({"ok": True}),
            )
        )
        db.commit()
        return u.id, v.id, j_old.id
    finally:
        db.close()


def test_list_videos_search_and_last_job(client: TestClient, library_seed: tuple[int, int, int]) -> None:
    uid, video_id, _jid = library_seed
    r = client.get(
        "/api/v1/videos",
        params={"search": "interview"},
        headers=_auth_headers(uid),
    )
    assert r.status_code == 200
    data = r.json()
    assert data["total"] >= 1
    row = next(x for x in data["items"] if x["id"] == video_id)
    assert row["filename"] == "interview_clip_01.mp4"
    assert row["size_bytes"] == 44354765
    assert "MB" in row["size_display"]
    assert row["last_job_status"] == "processing"
    assert row["job_count"] == 2


def test_list_analysis_jobs_status_filter(client: TestClient, library_seed: tuple[int, int, int]) -> None:
    uid, _vid, completed_jid = library_seed
    r = client.get(
        "/api/v1/analysis-jobs",
        params={"status": "completed"},
        headers=_auth_headers(uid),
    )
    assert r.status_code == 200
    data = r.json()
    ids = {x["id"] for x in data["items"]}
    assert completed_jid in ids
    for item in data["items"]:
        assert item["status"] == "completed"
        if item["id"] == completed_jid:
            assert item["has_results"] is True
            assert item["job_ref"] == f"job-{completed_jid}"


def test_jobs_for_video(client: TestClient, library_seed: tuple[int, int, int]) -> None:
    uid, video_id, _jid = library_seed
    r = client.get(
        f"/api/v1/videos/{video_id}/analysis-jobs",
        headers=_auth_headers(uid),
    )
    assert r.status_code == 200
    assert r.json()["total"] == 2


def test_get_job_detail_include_results(client: TestClient, library_seed: tuple[int, int, int]) -> None:
    uid, _vid, completed_jid = library_seed
    r = client.get(
        f"/api/v1/analysis-jobs/{completed_jid}",
        params={"include_results": True},
        headers=_auth_headers(uid),
    )
    assert r.status_code == 200
    body = r.json()
    assert body["results"] is not None
    assert body["results"]["summary"] == {"ok": True}


def test_videos_exclude_session_placeholders(client: TestClient) -> None:
    r = client.get("/api/v1/consent/policy")
    assert r.status_code == 200
    version = r.json()["version"]
    sid = f"session-lib-ph-{uuid.uuid4().hex[:10]}"
    reg = client.post(
        "/api/v1/consent/register",
        json={
            "participant_email": f"ph_{uuid.uuid4().hex[:8]}@example.com",
            "participant_name": "PH",
            "accepted": True,
            "consent_version": version,
            "mobile_session_id": sid,
        },
    )
    assert reg.status_code == 200
    user_id = reg.json()["user_id"]
    headers = _auth_headers(user_id)

    r2 = client.get(
        "/api/v1/videos",
        params={"exclude_session_placeholders": True, "search": sid},
        headers=headers,
    )
    assert r2.status_code == 200
    assert all(sid not in x["filename"] for x in r2.json()["items"])

    r3 = client.get(
        "/api/v1/videos",
        params={"exclude_session_placeholders": False, "search": sid},
        headers=headers,
    )
    assert r3.status_code == 200
    assert any(x["filename"] == sid for x in r3.json()["items"])
