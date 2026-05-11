from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class VideoLibraryItem(BaseModel):
    id: int
    filename: str = Field(description="Original upload filename (display name).")
    size_bytes: int | None
    size_display: str
    uploaded_at: datetime
    duration_seconds: float | None = None
    last_job_status: str | None = Field(
        default=None,
        description="queued | processing | completed | failed; null if no jobs yet.",
    )
    last_job_id: int | None = None
    job_count: int = 0


class VideoLibraryListResponse(BaseModel):
    items: list[VideoLibraryItem]
    total: int


class AnalysisJobListItem(BaseModel):
    id: int
    job_ref: str = Field(description="Stable string id for UI, e.g. job-42.")
    video_id: int
    filename: str
    status: str = Field(description="queued | processing | completed | failed.")
    submitted_at: datetime
    duration_seconds: float | None = None
    has_results: bool = False
    error_message: str | None = None


class AnalysisJobListResponse(BaseModel):
    items: list[AnalysisJobListItem]
    total: int


class AnalysisJobDetailResponse(AnalysisJobListItem):
    started_at: datetime | None = None
    completed_at: datetime | None = None
    results: dict[str, Any] | None = Field(
        default=None,
        description="Parsed feature JSON blobs when include_results=true.",
    )
