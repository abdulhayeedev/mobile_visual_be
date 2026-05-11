"""Request/response models for consent registration."""

from pydantic import BaseModel, EmailStr, Field


class ConsentPolicyResponse(BaseModel):
    """Public consent policy for display in the mobile app."""

    version: str = Field(description="Policy version string; must match consent registration.")
    title: str
    summary: str
    full_text: str


class ConsentRegisterRequest(BaseModel):
    """Record informed consent before or after uploading (session-scoped, no raw video stored here)."""

    participant_email: EmailStr
    participant_name: str = Field(..., min_length=1, max_length=255)
    accepted: bool = Field(description="User explicitly accepted the policy version.")
    consent_version: str = Field(
        ...,
        min_length=1,
        max_length=32,
        description="Must match the current policy version from GET /consent/policy.",
    )
    mobile_session_id: str = Field(
        ...,
        min_length=8,
        max_length=128,
        description="Opaque ID from the mobile client linking consent to an upload session.",
    )


class ConsentRegisterResponse(BaseModel):
    """IDs for audit trail; mobile app should store these locally."""

    user_id: int
    video_session_id: int
    consent_id: int
    accepted: bool
    consent_version: str
    message: str
