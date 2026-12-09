"""Project-neutral selection of the stored output for a Content Job."""

from typing import Any

from .private_storage import signed_storage_url


def media_urls_for_job(job: dict[str, Any]) -> list[str]:
    package = job.get("content_package") or {}
    if package.get("pipeline_route") == "VIDEO":
        path = str(job.get("video_storage_path") or "").strip()
        return [signed_storage_url("content-video", path)] if path else []
    path = str(package.get("asset_storage_path") or "").strip()
    return [signed_storage_url("content-assets", path)] if path else []
