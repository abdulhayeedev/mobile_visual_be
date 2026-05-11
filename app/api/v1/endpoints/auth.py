from __future__ import annotations

from jose import JWTError
from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core.jwt_tokens import create_access_token, create_refresh_token, decode_token
from app.core.security import hash_password, verify_password
from app.models.user import User
from app.schemas.auth import (
    AccessTokenResponse,
    AuthResponse,
    RefreshRequest,
    UserLoginRequest,
    UserPublic,
    UserRegisterRequest,
)

router = APIRouter()


def _normalize_email(email: str) -> str:
    return email.strip().lower()


@router.post(
    "/auth/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a user account and return JWT tokens",
)
def register(body: UserRegisterRequest, db: DbSession) -> AuthResponse:
    email = _normalize_email(body.email)
    existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if existing:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )
    user = User(
        email=email,
        full_name=body.full_name.strip(),
        hashed_password=hash_password(body.password),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return AuthResponse(
        user=UserPublic.model_validate(user),
        access_token=create_access_token(user.id),
        refresh_token=create_refresh_token(user.id),
    )


@router.post(
    "/auth/login",
    response_model=AuthResponse,
    summary="Authenticate and return JWT tokens",
)
def login(body: UserLoginRequest, db: DbSession) -> AuthResponse:
    email = _normalize_email(body.email)
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None or not verify_password(body.password, user.hashed_password):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="User account is disabled.",
        )
    return AuthResponse(
        user=UserPublic.model_validate(user),
        access_token=create_access_token(user.id),
        refresh_token=create_refresh_token(user.id),
    )


@router.post(
    "/auth/refresh",
    response_model=AccessTokenResponse,
    summary="Obtain a new access token using a refresh token",
)
def refresh_access_token(body: RefreshRequest, db: DbSession) -> AccessTokenResponse:
    try:
        payload = decode_token(body.refresh_token)
    except JWTError:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        )
    if payload.get("typ") != "refresh":
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type.",
        )
    sub = payload.get("sub")
    if sub is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload.",
        )
    try:
        user_id = int(sub)
    except (TypeError, ValueError):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload.",
        )
    user = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        )
    return AccessTokenResponse(access_token=create_access_token(user.id))


@router.get(
    "/auth/me",
    response_model=UserPublic,
    summary="Current user (requires Bearer access token)",
)
def me(current_user: CurrentUser) -> User:
    return current_user
