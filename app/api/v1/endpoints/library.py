"""
Library and analysis-job listing for dashboard UIs (videos table, jobs table).
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import CurrentUser, DbSession
from app.core.constants import JobStatus
from app.models.analysis_job import AnalysisJob
from app.models.feature_result import FeatureResult
from app.models.video import Video
from app.schemas.library import (
    AnalysisJobDetailResponse,
    AnalysisJobListItem,
    AnalysisJobListResponse,
    VideoLibraryItem,
    VideoLibraryListResponse,
)

router = APIRouter()


def _format_byte_size(num_bytes: int | None) -> str:
    if num_bytes is None:
        return "—"
    if num_bytes < 1024:
        return f"{num_bytes} B"
    kb = num_bytes / 1024.0
    if kb < 1024:
        return f"{kb:.1f} KB"
    mb = kb / 1024.0
    if mb < 1024:
        return f"{mb:.1f} MB"
    return f"{mb / 1024.0:.1f} GB"


def _db_status_from_api_filter(api_status: str) -> str:
    s = api_status.strip().lower()
    if s == "queued":
        return JobStatus.PENDING.value
    if s in (JobStatus.PENDING.value, JobStatus.PROCESSING.value, JobStatus.COMPLETED.value, JobStatus.FAILED.value):
        return s
    raise HTTPException(
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=(
            "status must be one of: all, queued, pending, processing, completed, failed "
            "(queued and pending both mean DB pending)."
        ),
    )


def _api_status_from_db(db_status: str) -> str:
    if db_status == JobStatus.PENDING.value:
        return "queued"
    return db_status


def _video_filter_conditions(
    *,
    user_id: int | None,
    search: str | None,
    exclude_session_placeholders: bool,
) -> list[ColumnElement[bool]]:
    conds: list[ColumnElement[bool]] = []
    if user_id is not None:
        conds.append(Video.user_id == user_id)
    if search and search.strip():
        conds.append(Video.original_filename.ilike(f"%{search.strip()}%"))
    if exclude_session_placeholders:
        conds.append(~Video.file_path.like("session:%"))
    return conds


def _latest_jobs_and_counts(db: Session, video_ids: list[int]) -> tuple[dict[int, AnalysisJob], dict[int, int]]:
    if not video_ids:
        return {}, {}
    mj = (
        select(AnalysisJob.video_id, func.max(AnalysisJob.id).label("jid"))
        .where(AnalysisJob.video_id.in_(video_ids))
        .group_by(AnalysisJob.video_id)
    )
    pairs = list(db.execute(mj).all())
    jids = [row.jid for row in pairs]
    job_by_video: dict[int, AnalysisJob] = {}
    if jids:
        jobs = db.execute(select(AnalysisJob).where(AnalysisJob.id.in_(jids))).scalars().all()
        job_by_video = {j.video_id: j for j in jobs}
    cnt_stmt = (
        select(AnalysisJob.video_id, func.count(AnalysisJob.id))
        .where(AnalysisJob.video_id.in_(video_ids))
        .group_by(AnalysisJob.video_id)
    )
    count_map = {vid: int(c) for vid, c in db.execute(cnt_stmt).all()}
    return job_by_video, count_map


def _job_has_results(job: AnalysisJob) -> bool:
    if job.status != JobStatus.COMPLETED.value:
        return False
    fr = job.feature_result
    if fr is None:
        return False
    for blob in (
        fr.visual_features_json,
        fr.audio_features_json,
        fr.multimodal_features_json,
        fr.summary_json,
    ):
        if blob and blob.strip():
            return True
    return False


def _parse_feature_result(fr: FeatureResult | None) -> dict[str, Any] | None:
    if fr is None:
        return None
    out: dict[str, Any] = {}
    for key, raw in (
        ("visual_features", fr.visual_features_json),
        ("audio_features", fr.audio_features_json),
        ("multimodal_features", fr.multimodal_features_json),
        ("summary", fr.summary_json),
    ):
        if raw and raw.strip():
            try:
                out[key] = json.loads(raw)
            except json.JSONDecodeError:
                out[key] = None
        else:
            out[key] = None
    if all(v is None for v in out.values()):
        return None
    return out


@router.get(
    "/videos",
    response_model=VideoLibraryListResponse,
    summary="List ingested videos (media library)",
)
def list_videos(
    current_user: CurrentUser,
    db: DbSession,
    search: str | None = Query(None, description="Case-insensitive substring match on original filename."),
    exclude_session_placeholders: bool = Query(
        True,
        description="Exclude consent session placeholder rows (file_path session:…).",
    ),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
) -> VideoLibraryListResponse:
    conds = _video_filter_conditions(
        user_id=current_user.id,
        search=search,
        exclude_session_placeholders=exclude_session_placeholders,
    )

    count_stmt = select(func.count(Video.id))
    if conds:
        count_stmt = count_stmt.where(*conds)
    total = int(db.scalar(count_stmt) or 0)

    list_stmt = select(Video).order_by(Video.created_at.desc()).offset(skip).limit(limit)
    if conds:
        list_stmt = list_stmt.where(*conds)
    videos = list(db.execute(list_stmt).scalars().all())

    vids = [v.id for v in videos]
    job_by_video, count_map = _latest_jobs_and_counts(db, vids)

    items: list[VideoLibraryItem] = []
    for v in videos:
        job = job_by_video.get(v.id)
        items.append(
            VideoLibraryItem(
                id=v.id,
                filename=v.original_filename,
                size_bytes=v.file_size,
                size_display=_format_byte_size(v.file_size),
                uploaded_at=v.created_at,
                duration_seconds=v.duration_seconds,
                last_job_status=_api_status_from_db(job.status) if job else None,
                last_job_id=job.id if job else None,
                job_count=count_map.get(v.id, 0),
            )
        )
    return VideoLibraryListResponse(items=items, total=total)


@router.get(
    "/videos/{video_id}/analysis-jobs",
    response_model=AnalysisJobListResponse,
    summary="List analysis jobs for one video (View jobs)",
)
def list_jobs_for_video(
    video_id: int,
    current_user: CurrentUser,
    db: DbSession,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
) -> AnalysisJobListResponse:
    video = db.get(Video, video_id)
    if video is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Video not found.")
    if video.user_id != current_user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Video not found.")

    conds = [AnalysisJob.video_id == video_id]
    count_stmt = select(func.count(AnalysisJob.id)).where(*conds)
    total = int(db.scalar(count_stmt) or 0)

    stmt = (
        select(AnalysisJob)
        .where(*conds)
        .options(joinedload(AnalysisJob.video), joinedload(AnalysisJob.feature_result))
        .order_by(AnalysisJob.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    jobs = list(db.execute(stmt).unique().scalars().all())

    items = [
        AnalysisJobListItem(
            id=j.id,
            job_ref=f"job-{j.id}",
            video_id=j.video_id,
            filename=j.video.original_filename,
            status=_api_status_from_db(j.status),
            submitted_at=j.created_at,
            duration_seconds=j.video.duration_seconds,
            has_results=_job_has_results(j),
            error_message=j.error_message,
        )
        for j in jobs
    ]
    return AnalysisJobListResponse(items=items, total=total)


@router.get(
    "/analysis-jobs",
    response_model=AnalysisJobListResponse,
    summary="List analysis jobs (filterable by status)",
)
def list_analysis_jobs(
    current_user: CurrentUser,
    db: DbSession,
    status_filter: str = Query(
        "all",
        alias="status",
        description="all | queued | processing | completed | failed (queued = DB pending).",
    ),
    video_id: int | None = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
) -> AnalysisJobListResponse:
    conds: list[Any] = [AnalysisJob.user_id == current_user.id]
    sf = status_filter.strip().lower()
    if sf != "all":
        db_st = _db_status_from_api_filter(sf)
        conds.append(AnalysisJob.status == db_st)
    if video_id is not None:
        conds.append(AnalysisJob.video_id == video_id)

    count_stmt = select(func.count(AnalysisJob.id))
    if conds:
        count_stmt = count_stmt.where(*conds)
    total = int(db.scalar(count_stmt) or 0)

    stmt = (
        select(AnalysisJob)
        .options(joinedload(AnalysisJob.video), joinedload(AnalysisJob.feature_result))
        .order_by(AnalysisJob.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    if conds:
        stmt = stmt.where(*conds)
    jobs = list(db.execute(stmt).unique().scalars().all())

    items = [
        AnalysisJobListItem(
            id=j.id,
            job_ref=f"job-{j.id}",
            video_id=j.video_id,
            filename=j.video.original_filename,
            status=_api_status_from_db(j.status),
            submitted_at=j.created_at,
            duration_seconds=j.video.duration_seconds,
            has_results=_job_has_results(j),
            error_message=j.error_message,
        )
        for j in jobs
    ]
    return AnalysisJobListResponse(items=items, total=total)


@router.get(
    "/analysis-jobs/{job_id}",
    response_model=AnalysisJobDetailResponse,
    summary="Get one analysis job (optional full result JSON)",
)
def get_analysis_job(
    job_id: int,
    current_user: CurrentUser,
    db: DbSession,
    include_results: bool = Query(False, description="Include parsed feature JSON from feature_results."),
) -> AnalysisJobDetailResponse:
    stmt = (
        select(AnalysisJob)
        .where(AnalysisJob.id == job_id)
        .options(joinedload(AnalysisJob.video), joinedload(AnalysisJob.feature_result))
    )
    job = db.execute(stmt).unique().scalar_one_or_none()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Analysis job not found.")
    if job.user_id != current_user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Analysis job not found.")

    results = _parse_feature_result(job.feature_result) if include_results else None
    return AnalysisJobDetailResponse(
        id=job.id,
        job_ref=f"job-{job.id}",
        video_id=job.video_id,
        filename=job.video.original_filename,
        status=_api_status_from_db(job.status),
        submitted_at=job.created_at,
        duration_seconds=job.video.duration_seconds,
        has_results=_job_has_results(job),
        error_message=job.error_message,
        started_at=job.started_at,
        completed_at=job.completed_at,
        results=results,
    )
