"""JWT access and refresh tokens (stateless, HS256)."""

from __future__ import annotations

import time
from datetime import timedelta
from typing import Any

from jose import jwt

from app.core.config import settings


def _encode(payload: dict[str, Any], expires_delta: timedelta) -> str:
    exp = int(time.time()) + int(expires_delta.total_seconds())
    to_encode = {**payload, "exp": exp}
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_access_token(user_id: int) -> str:
    return _encode(
        {"sub": str(user_id), "typ": "access"},
        timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    )


def create_refresh_token(user_id: int) -> str:
    return _encode(
        {"sub": str(user_id), "typ": "refresh"},
        timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )


def decode_token(token: str) -> dict[str, Any]:
    return jwt.decode(
        token,
        settings.SECRET_KEY,
        algorithms=[settings.ALGORITHM],
    )
