"""Shared signed media URL helpers for SoloForge storage workflows."""
from __future__ import annotations
import json, os, urllib.parse, urllib.request
from typing import Any

def _required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value: raise RuntimeError(f"{name} is required")
    return value

def signed_storage_url(bucket: str, object_path: str, expires_in: int = 1200) -> str:
    base_url = _required_env("SUPABASE_URL").rstrip("/")
    secret_key = _required_env("SUPABASE_SECRET_KEY")
    encoded_path = urllib.parse.quote(object_path, safe="/")
    data = json.dumps({"expiresIn": max(300, min(expires_in, 3600))}).encode("utf-8")
    request = urllib.request.Request(f"{base_url}/storage/v1/object/sign/{bucket}/{encoded_path}", data=data,
        headers={"apikey": secret_key, "Authorization": f"Bearer {secret_key}", "Content-Type": "application/json", "Accept": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=30) as response: payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc: raise RuntimeError("Could not create media URL") from exc
    signed = payload.get("signedURL") or payload.get("signedUrl")
    if not signed: raise RuntimeError("Storage did not return a signed media URL")
    value = str(signed)
    return value if value.startswith("http") else f"{base_url}/storage/v1{value}"

def media_urls_for_job(job: dict[str, Any]) -> list[str]:
    route = str((job.get("content_package") or {}).get("pipeline_route") or "")
    if route == "VIDEO":
        path = str(job.get("video_storage_path") or "").strip()
        return [signed_storage_url("content-video", path)] if path else []
    package = dict(job.get("content_package") or {})
    path = str(package.get("asset_storage_path") or "").strip()
    return [signed_storage_url("content-assets", path)] if path else []
