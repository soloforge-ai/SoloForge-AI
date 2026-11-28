from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import urllib.parse

from backend.shared_supabase import supabase_request as _supabase_request


_METRIC_FIELDS = (
    "views",
    "impressions",
    "reach",
    "reactions",
    "comments",
    "shares",
    "saves",
    "clicks",
    "watch_time_seconds",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def store_import_snapshot(
    item: dict[str, Any],
) -> dict[str, Any]:
    job_id = str(item.get("content_job_id") or "").strip()
    if not job_id:
        raise ValueError("content_job_id is required")

    encoded = urllib.parse.quote(job_id, safe="")
    jobs = _supabase_request(
        "GET",
        f"content_jobs?id=eq.{encoded}&select=id&limit=1",
    ) or []
    if not jobs:
        raise ValueError(f"Unknown content job: {job_id}")

    job = dict(jobs[0])
    body: dict[str, Any] = {
        "content_job_id": job_id,
        "platform": str(item.get("platform") or "").strip().lower(),
        "source": "import",
        "platform_post_id": item.get("platform_post_id"),
        "metadata": dict(item.get("metadata") or {}),
    }
    if not body["platform"]:
        raise ValueError("platform is required")

    for key in _METRIC_FIELDS:
        value = item.get(key)
        if value is not None:
            body[key] = value

    observed_at = item.get("observed_at")
    if observed_at:
        body["observed_at"] = observed_at

    rows = _supabase_request(
        "POST",
        "content_performance_snapshots",
        body=body,
        prefer="return=representation",
    ) or []
    if not rows:
        raise RuntimeError("Performance snapshot was not stored")
    return dict(rows[0])


def aggregate_latest_snapshots(rows: list[dict[str, Any]]) -> dict[str, Any]:
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for raw in rows:
        row = dict(raw)
        key = (
            str(row.get("content_job_id") or ""),
            str(row.get("platform") or ""),
        )
        if key not in latest:
            latest[key] = row

    total_views = 0
    total_reactions = 0
    total_comments = 0
    total_shares = 0
    total_saves = 0
    total_clicks = 0

    for row in latest.values():
        total_views += int(row.get("views") or 0)
        total_reactions += int(row.get("reactions") or 0)
        total_comments += int(row.get("comments") or 0)
        total_shares += int(row.get("shares") or 0)
        total_saves += int(row.get("saves") or 0)
        total_clicks += int(row.get("clicks") or 0)

    interactions = (
        total_reactions
        + total_comments
        + total_shares
        + total_saves
        + total_clicks
    )
    engagement_rate = (
        round((interactions / total_views) * 100, 2)
        if total_views > 0
        else None
    )

    return {
        "latest_series": len(latest),
        "total_views": total_views,
        "total_reactions": total_reactions,
        "total_comments": total_comments,
        "total_shares": total_shares,
        "total_saves": total_saves,
        "total_clicks": total_clicks,
        "total_interactions": interactions,
        "engagement_rate_percent": engagement_rate,
    }
