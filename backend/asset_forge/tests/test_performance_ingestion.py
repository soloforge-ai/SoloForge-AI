from __future__ import annotations

from backend.asset_forge.backend import performance_ingestion


def test_aggregate_latest_snapshots_deduplicates_time_series() -> None:
    rows = [
        {
            "content_job_id": "job-1",
            "platform": "tiktok",
            "views": 120,
            "reactions": 10,
            "comments": 2,
            "shares": 1,
            "saves": 3,
            "clicks": 4,
        },
        {
            "content_job_id": "job-1",
            "platform": "tiktok",
            "views": 100,
            "reactions": 8,
            "comments": 1,
            "shares": 1,
            "saves": 2,
            "clicks": 3,
        },
        {
            "content_job_id": "job-2",
            "platform": "instagram",
            "views": 80,
            "reactions": 5,
            "comments": 1,
            "shares": 0,
            "saves": 2,
            "clicks": 0,
        },
    ]

    result = performance_ingestion.aggregate_latest_snapshots(rows)

    assert result["latest_series"] == 2
    assert result["total_views"] == 200
    assert result["total_interactions"] == 28
    assert result["engagement_rate_percent"] == 14.0
