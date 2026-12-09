"""Final video renderer for SoloForge content jobs."""

from __future__ import annotations

from backend.execution_policy import generation_execution_authorized

import asyncio
import hashlib
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from backend.local_video import SubtitleCue as SubtitleCue, render_local_video
from backend.asset_provider import (
    CharacterAssetError, requires_ceo_asset_review, require_ceo_asset_review,
    require_ceo_render_provenance,
)
from backend.shared_supabase import supabase_request as _supabase_request

AUDIO_BUCKET = "content-audio"
CONTENT_ASSET_BUCKET = "content-assets"
VIDEO_BUCKET = "content-video"


def _required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


def _storage_download(bucket: str, object_path: str, destination: Path) -> None:
    base_url = _required_env("SUPABASE_URL").rstrip("/")
    secret_key = _required_env("SUPABASE_SECRET_KEY")
    encoded_path = urllib.parse.quote(object_path, safe="/")
    req = urllib.request.Request(
        f"{base_url}/storage/v1/object/{bucket}/{encoded_path}",
        headers={"apikey": secret_key, "Authorization": f"Bearer {secret_key}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            destination.write_bytes(response.read())
    except Exception as exc:
        raise RuntimeError("Storage download failed") from exc


def _download_url(url: str, destination: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "SoloForge-Final-Renderer/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            destination.write_bytes(response.read())
    except Exception as exc:
        raise RuntimeError("Base video download failed") from exc


def create_signed_video_url(job_id: str, expires_in: int = 600) -> str:
    """Create a short-lived signed URL for a finished private content video."""
    encoded_job_id = urllib.parse.quote(job_id, safe="")
    rows = _supabase_request(
        "GET",
        f"content_jobs?id=eq.{encoded_job_id}&status=eq.READY_TO_PUBLISH&content_package->>byop_principal=is.null"
        "&select=video_storage_path&limit=1",
    ) or []
    if not rows or not rows[0].get("video_storage_path"):
        raise ValueError("Final video is not ready")

    object_path = str(rows[0]["video_storage_path"])
    base_url = _required_env("SUPABASE_URL").rstrip("/")
    secret_key = _required_env("SUPABASE_SECRET_KEY")
    encoded_path = urllib.parse.quote(object_path, safe="/")
    payload = json.dumps({"expiresIn": max(60, min(int(expires_in), 3600))}).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/storage/v1/object/sign/{VIDEO_BUCKET}/{encoded_path}",
        data=payload,
        headers={
            "apikey": secret_key,
            "Authorization": f"Bearer {secret_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            body = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        raise RuntimeError("Could not create signed final-video URL") from exc

    signed = body.get("signedURL") or body.get("signedUrl")
    if not signed:
        raise RuntimeError("Supabase did not return a signed URL")
    return signed if str(signed).startswith("http") else f"{base_url}/storage/v1{signed}"


def _storage_upload(bucket: str, object_path: str, local_path: Path, content_type: str) -> None:
    base_url = _required_env("SUPABASE_URL").rstrip("/")
    secret_key = _required_env("SUPABASE_SECRET_KEY")
    encoded_path = urllib.parse.quote(object_path, safe="/")
    req = urllib.request.Request(
        f"{base_url}/storage/v1/object/{bucket}/{encoded_path}",
        data=local_path.read_bytes(),
        headers={
            "apikey": secret_key,
            "Authorization": f"Bearer {secret_key}",
            "Content-Type": content_type,
            "x-upsert": "true",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            response.read()
    except Exception as exc:
        raise RuntimeError("Storage upload failed") from exc


def _duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return float(result.stdout.strip())


def _recover_stale_rendering(stale_minutes: int = 10) -> int:
    cutoff = datetime.now(timezone.utc).timestamp() - (stale_minutes * 60)
    cutoff_iso = datetime.fromtimestamp(cutoff, timezone.utc).isoformat()
    rows = _supabase_request(
        "GET",
        "content_jobs?status=eq.FINAL_RENDERING"
        "&content_package->>byop_principal=is.null"
        "&render_status=eq.RENDERING"
        f"&updated_at=lt.{urllib.parse.quote(cutoff_iso, safe='')}"
        "&select=id,retry_count",
    ) or []
    recovered = 0
    for row in rows:
        job_id = urllib.parse.quote(str(row["id"]), safe="")
        retry_count = int(row.get("retry_count") or 0) + 1
        next_status = "AUDIO_READY" if retry_count <= 2 else "RENDER_FAILED"
        _supabase_request(
            "PATCH",
            f"content_jobs?id=eq.{job_id}&status=eq.FINAL_RENDERING",
            body={
                "status": next_status,
                "render_status": "PENDING" if next_status == "AUDIO_READY" else "FAILED",
                "retry_count": retry_count,
                "error_message": "Recovered stale render after worker restart/OOM",
            },
        )
        recovered += 1
    return recovered


def _claim_ready_job(job_id: str) -> dict[str, Any] | None:
    encoded = urllib.parse.quote(job_id, safe="")
    rows = _supabase_request(
        "GET",
        f"content_jobs?id=eq.{encoded}&status=eq.AUDIO_READY"
        "&content_package->>byop_principal=is.null"
        "&select=id,idea_flow_id,script,video_url,audio_storage_path,retry_count,content_package"
        "&limit=1",
    ) or []
    if not rows:
        return None

    row = dict(rows[0])
    package = dict(row.get("content_package") or {})
    if not row.get("video_url") and not package.get("asset_storage_path"):
        _supabase_request(
            "PATCH",
            f"content_jobs?id=eq.{encoded}&status=eq.AUDIO_READY",
            body={
                "render_status": "BLOCKED_NO_VIDEO",
                "render_mode": "WAITING_FOR_BASE_VISUAL",
                "render_qa": {
                    "status": "BLOCKED",
                    "reason": "video_url or asset_storage_path is required before final render",
                },
            },
        )
        return None

    updated = _supabase_request(
        "PATCH",
        f"content_jobs?id=eq.{encoded}&status=eq.AUDIO_READY",
        body={
            "status": "FINAL_RENDERING",
            "render_status": "RENDERING",
            "render_mode": "MUX_VOICE_AND_SUBTITLES",
            "error_message": None,
        },
        prefer="return=representation",
    ) or []
    return dict(updated[0]) if updated else None


def _claim_ready(limit: int = 1) -> list[dict[str, Any]]:
    rows = _supabase_request(
        "GET",
        "content_jobs?status=eq.AUDIO_READY"
        "&content_package->>byop_principal=is.null"
        "&select=id,idea_flow_id,script,video_url,audio_storage_path,retry_count,content_package"
        f"&order=updated_at.asc&limit={limit}",
    ) or []
    claimed: list[dict[str, Any]] = []
    for row in rows:
        job_id = urllib.parse.quote(str(row["id"]), safe="")
        package = dict(row.get("content_package") or {})
        if not row.get("video_url") and not package.get("asset_storage_path"):
            _supabase_request(
                "PATCH",
                f"content_jobs?id=eq.{job_id}&status=eq.AUDIO_READY",
                body={
                    "render_status": "BLOCKED_NO_VIDEO",
                    "render_mode": "WAITING_FOR_BASE_VISUAL",
                    "render_qa": {
                        "status": "BLOCKED",
                        "reason": "video_url or asset_storage_path is required before final render",
                    },
                },
            )
            continue
        updated = _supabase_request(
            "PATCH",
            f"content_jobs?id=eq.{job_id}&status=eq.AUDIO_READY",
            body={
                "status": "FINAL_RENDERING",
                "render_status": "RENDERING",
                "render_mode": "MUX_VOICE_AND_SUBTITLES",
                "error_message": None,
            },
            prefer="return=representation",
        ) or []
        if updated:
            claimed.append(dict(updated[0]))
    return claimed


def _finish(job: dict[str, Any], object_path: str, qa: dict[str, Any]) -> None:
    try:
        package = dict(job.get("content_package") or {})
        require_ceo_asset_review(package)
        if requires_ceo_asset_review(package) and package.get("pipeline_route") != "VIDEO":
            raise ValueError("CEO video rendering requires a VIDEO route")
        require_ceo_render_provenance({**job, "video_storage_path": object_path, "render_qa": qa})
    except ValueError as exc:
        raise CharacterAssetError(str(exc)) from exc
    job_id = urllib.parse.quote(str(job["id"]), safe="")
    _supabase_request(
        "PATCH",
        f"content_jobs?id=eq.{job_id}&status=eq.FINAL_RENDERING",
        body={
            "status": "READY_TO_PUBLISH",
            "render_status": "READY",
            "video_storage_path": object_path,
            "render_generated_at": datetime.now(timezone.utc).isoformat(),
            "render_qa": qa,
            "qa_status": "PASS",
            "error_message": None,
        },
    )


def _fail(job: dict[str, Any], exc: Exception) -> None:
    job_id = urllib.parse.quote(str(job["id"]), safe="")
    retry_count = int(job.get("retry_count") or 0) + 1
    status = "AUDIO_READY" if retry_count <= 2 and not isinstance(exc, CharacterAssetError) else "RENDER_FAILED"
    _supabase_request(
        "PATCH",
        f"content_jobs?id=eq.{job_id}",
        body={
            "status": status,
            "render_status": "PENDING" if status == "AUDIO_READY" else "FAILED",
            "retry_count": retry_count,
            "error_message": f"{type(exc).__name__}: {str(exc)[:500]}",
        },
    )


def _process_claimed_render(job: dict[str, Any]) -> bool:
    try:
        package = dict(job.get("content_package") or {})
        ceo = requires_ceo_asset_review(package)
        if ceo:
            try:
                require_ceo_asset_review(package)
                if package.get("pipeline_route") != "VIDEO":
                    raise ValueError("CEO video rendering requires a VIDEO route")
                if job.get("video_url"):
                    raise ValueError("CEO rendering rejects existing video_url; regenerate from the approved image")
            except ValueError as exc:
                raise CharacterAssetError(str(exc)) from exc
        if not job.get("audio_storage_path"):
            raise ValueError("audio_storage_path is missing")
        with TemporaryDirectory(prefix="soloforge_render_") as tmp:
            root = Path(tmp)
            base_video = root / "base.mp4"
            audio = root / "voice.mp3"
            output = root / "final.mp4"

            _storage_download(AUDIO_BUCKET, str(job["audio_storage_path"]), audio)
            audio_duration = _duration(audio)

            package = dict(job.get("content_package") or {})
            if job.get("video_url"):
                _download_url(str(job["video_url"]), base_video)
            else:
                still = root / "base.png"
                asset_path = str(package.get("asset_storage_path") or "")
                if not asset_path:
                    raise ValueError("asset_storage_path is missing")
                _storage_download(CONTENT_ASSET_BUCKET, asset_path, still)
                if ceo and hashlib.sha256(still.read_bytes()).hexdigest() != package["asset_review_sha256"]:
                    raise CharacterAssetError("Downloaded CEO image does not match its approved SHA-256")
                subprocess.run(
                    [
                        "ffmpeg", "-y",
                        "-loop", "1", "-i", str(still),
                        "-t", f"{audio_duration:.3f}",
                        "-vf",
                        "scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,format=yuv420p",
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26",
                        "-pix_fmt", "yuv420p",
                        str(base_video),
                    ],
                    check=True,
                    capture_output=True,
                )

            qa = render_local_video(
                base_video, audio, str(job.get("script") or ""), output,
                duration_policy="voiceover",
            )

            object_path = f"{job['id']}/final.mp4"
            if ceo:
                output_sha256 = hashlib.sha256(output.read_bytes()).hexdigest()
                object_path = f"{job['id']}/{output_sha256}.mp4"
                qa.update({
                    "source_asset_sha256": package["asset_review_sha256"],
                    "source_asset_storage_path": package["asset_storage_path"],
                    "output_sha256": output_sha256,
                    "output_storage_path": object_path,
                })
            _storage_upload(VIDEO_BUCKET, object_path, output, "video/mp4")

        _finish(job, object_path, qa)
        return True
    except Exception as exc:
        print("final_render_error", {
            "idea_flow_id": job.get("idea_flow_id"),
            "exception_type": type(exc).__name__,
        })
        _fail(job, exc)
        return False


def process_audio_ready_job(job_id: str) -> bool:
    if not generation_execution_authorized():
        return False
    job = _claim_ready_job(job_id)
    return _process_claimed_render(job) if job is not None else False


def process_audio_ready_once() -> int:
    if not generation_execution_authorized():
        return 0
    try:
        _recover_stale_rendering()
    except Exception as exc:
        print("final_render_recovery_error", {"exception_type": type(exc).__name__})
    return sum(1 for job in _claim_ready() if _process_claimed_render(job))


async def final_render_worker_loop() -> None:
    await asyncio.sleep(8)
    while True:
        try:
            await asyncio.to_thread(process_audio_ready_once)
        except Exception as exc:
            print("final_render_worker_loop_error", {"exception_type": type(exc).__name__})
        await asyncio.sleep(30)
