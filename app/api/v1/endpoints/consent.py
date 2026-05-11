"""
Informed consent registration backed by SQLAlchemy models.

Creates or reuses a ``User``, a placeholder ``Video`` row keyed by ``mobile_session_id``,
and a ``Consent`` row. This does **not** store uploaded video bytes (analysis uses ephemeral files).
"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DbSession
from app.core.consent_policy import POLICY_FULL_TEXT, POLICY_SUMMARY, POLICY_TITLE, POLICY_VERSION
from app.core.security import hash_password
from app.models.consent import Consent
from app.models.user import User
from app.models.video import Video
from app.schemas.consent import (
    ConsentPolicyResponse,
    ConsentRegisterRequest,
    ConsentRegisterResponse,
)

router = APIRouter()


@router.get(
    "/consent/policy",
    response_model=ConsentPolicyResponse,
    summary="Get current consent policy text and version",
)
def get_consent_policy() -> ConsentPolicyResponse:
    return ConsentPolicyResponse(
        version=POLICY_VERSION,
        title=POLICY_TITLE,
        summary=POLICY_SUMMARY,
        full_text=POLICY_FULL_TEXT,
    )


def _get_or_create_consent_user(db: Session, email: str, full_name: str) -> User:
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user:
        return user
    placeholder_pw = secrets.token_urlsafe(32)
    user = User(
        email=email,
        full_name=full_name,
        hashed_password=hash_password(placeholder_pw),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _get_or_create_session_video(db: Session, user_id: int, session_id: str) -> Video:
    video = db.execute(
        select(Video).where(
            Video.user_id == user_id,
            Video.original_filename == session_id,
        )
    ).scalar_one_or_none()
    if video:
        return video
    video = Video(
        user_id=user_id,
        filename=session_id,
        original_filename=session_id,
        file_path=f"session:{session_id}",
        file_size=None,
        duration_seconds=None,
        mime_type="application/x-research-session",
    )
    db.add(video)
    db.commit()
    db.refresh(video)
    return video


@router.post(
    "/consent/register",
    response_model=ConsentRegisterResponse,
    summary="Register or update informed consent for a mobile session",
)
def register_consent(body: ConsentRegisterRequest, db: DbSession) -> ConsentRegisterResponse:
    if body.consent_version != POLICY_VERSION:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail=(
                f"consent_version must match current policy {POLICY_VERSION!r}. "
                "Fetch GET /api/v1/consent/policy first."
            ),
        )

    user = _get_or_create_consent_user(db, body.participant_email, body.participant_name)
    video = _get_or_create_session_video(db, user.id, body.mobile_session_id)

    consent = db.execute(
        select(Consent).where(
            Consent.user_id == user.id,
            Consent.video_id == video.id,
        )
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc) if body.accepted else None

    if consent:
        consent.accepted = body.accepted
        consent.consent_version = body.consent_version
        consent.accepted_at = now
    else:
        consent = Consent(
            user_id=user.id,
            video_id=video.id,
            accepted=body.accepted,
            consent_version=body.consent_version,
            accepted_at=now,
        )
        db.add(consent)

    db.commit()
    db.refresh(consent)

    return ConsentRegisterResponse(
        user_id=user.id,
        video_session_id=video.id,
        consent_id=consent.id,
        accepted=consent.accepted,
        consent_version=consent.consent_version or body.consent_version,
        message="Consent recorded for this session.",
    )
