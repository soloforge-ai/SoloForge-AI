"""Final video renderer for SoloForge content jobs."""

from __future__ import annotations

from backend.execution_policy import generation_execution_authorized

import asyncio
import hashlib
import math
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Literal, Sequence

from backend.branding import BRAND_STAMP_VERSION, ffmpeg_brand_filter
from backend.asset_provider import (
    CharacterAssetError, requires_ceo_asset_review, require_ceo_asset_review,
    require_ceo_render_provenance,
)
from backend.shared_supabase import supabase_request as _supabase_request

AUDIO_BUCKET = "content-audio"
CONTENT_ASSET_BUCKET = "content-assets"
VIDEO_BUCKET = "content-video"
RENDER_VERSION = "final_render_v0.5_local_compose"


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


def _split_script(script: str, max_chars: int = 34) -> list[str]:
    """Split narration into subtitle-sized phrases while preserving authored line breaks."""
    raw = (script or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return []

    logical_lines = [line.strip() for line in raw.split("\n") if line.strip()]
    chunks: list[str] = []

    for line in logical_lines:
        clauses = [
            part.strip()
            for part in re.split(r"(?<=[.!?。！？])\s*|\s*[—–;:]\s*", line)
            if part.strip()
        ]
        for clause in clauses:
            if len(clause) <= max_chars:
                chunks.append(clause)
                continue

            words = clause.split()
            if len(words) <= 1:
                # Thai often has no spaces. Fall back to character windows rather than
                # allowing one subtitle to cover the entire screen.
                chunks.extend(
                    clause[i:i + max_chars].strip()
                    for i in range(0, len(clause), max_chars)
                    if clause[i:i + max_chars].strip()
                )
                continue

            current: list[str] = []
            for word in words:
                candidate = " ".join(current + [word])
                if current and len(candidate) > max_chars:
                    chunks.append(" ".join(current))
                    current = [word]
                else:
                    current.append(word)
            if current:
                chunks.append(" ".join(current))

    return chunks


def _srt_timestamp(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _write_srt(script: str, duration: float, path: Path) -> int:
    chunks = _split_script(script)
    if not chunks:
        raise ValueError("Script is empty")
    weights = [max(len(c), 1) for c in chunks]
    total = sum(weights)
    if not math.isfinite(duration) or duration <= 0 or round(duration * 1000) < len(chunks):
        raise ValueError("Insufficient subtitle duration")
    cursor = 0
    elapsed_weight = 0
    duration_ms = round(duration * 1000)
    cues = []
    for idx, (chunk, weight) in enumerate(zip(chunks, weights), start=1):
        elapsed_weight += weight
        end = min(duration_ms - (len(chunks) - idx),
                  max(cursor + 1, round(duration_ms * elapsed_weight / total)))
        cues.append(SubtitleCue(cursor / 1000, end / 1000, chunk))
        cursor = end
    return _write_subtitle_cues(cues, duration, path)


@dataclass(frozen=True)
class SubtitleCue:
    start: float
    end: float
    text: str


def _write_subtitle_cues(cues: Sequence[SubtitleCue], duration: float, path: Path) -> int:
    """Validate millisecond timing before writing; callers supply alignment evidence."""
    if not cues or not math.isfinite(duration) or duration <= 0:
        raise ValueError("Subtitle cues and positive duration required")
    previous_end = 0
    blocks = []
    for index, cue in enumerate(cues, 1):
        if not math.isfinite(cue.start) or not math.isfinite(cue.end):
            raise ValueError("Subtitle timing must be finite")
        start, end = round(cue.start * 1000), round(cue.end * 1000)
        text = cue.text.strip()
        if (cue.start < 0 or cue.end > duration or start < previous_end or end <= start
                or not text or "\n" in text or "\r" in text or "-->" in text):
            raise ValueError("Invalid subtitle timing or text")
        blocks.append(f"{index}\n{_srt_timestamp(start / 1000)} --> {_srt_timestamp(end / 1000)}\n{text}\n")
        previous_end = end
    path.write_text("\n".join(blocks), encoding="utf-8")
    return len(cues)


def _probe_media(path: Path, kind: Literal["video", "audio"]) -> dict[str, Any]:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
         "-show_streams", "-show_format", "-of", "json", str(path)],
        check=True, capture_output=True, text=True, timeout=30,
    )
    payload = json.loads(result.stdout)
    stream = next((s for s in payload.get("streams", []) if s.get("codec_type") == kind
                   and not s.get("disposition", {}).get("attached_pic")), None)
    if stream is None:
        raise ValueError(f"Required {kind} stream missing")
    duration = float(stream.get("duration") or payload.get("format", {}).get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError(f"Invalid {kind} duration")
    return {**stream, "duration_sec": duration}


def render_local_video(
    base_video: Path, narration: Path | None, script: str, output: Path, *,
    profile: str = "legacy", storyboard: dict[str, Any] | None = None,
    duration_policy: Literal["preserve_video", "voiceover"] = "preserve_video",
    subtitle_cues: Sequence[SubtitleCue] | None = None,
) -> dict[str, Any]:
    """Shared local FFmpeg engine; no provider, storage, job or authorization I/O.

    preserve_video pads shorter narration with silence and rejects longer audio.
    voiceover explicitly retains the legacy loop/trim behavior for worker jobs.
    Technical PASS never attests speech alignment or grants execution authority.
    Inputs are local trusted files; output must be a new path. Failed renders
    leave inputs and previous outputs intact and can be resumed with a new path.
    """
    if profile == "product_promo_v1":
        return _render_product_promo(base_video, narration, output, storyboard)
    if profile != "legacy" or narration is None:
        raise ValueError("Unknown profile or missing legacy narration")
    base_video, narration, output = (Path(p).resolve() for p in (base_video, narration, output))
    if duration_policy not in {"preserve_video", "voiceover"}:
        raise ValueError("Unknown duration policy")
    if output in {base_video, narration} or output.exists() or output.suffix.lower() != ".mp4":
        raise ValueError("Output must be a new MP4 path distinct from inputs")
    source_hashes = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (base_video, narration)]
    visual = _probe_media(base_video, "video")
    audio = _probe_media(narration, "audio")
    audio_duration = audio["duration_sec"]
    target_duration = visual["duration_sec"] if duration_policy == "preserve_video" else audio_duration
    if duration_policy == "preserve_video" and audio_duration > target_duration:
        raise ValueError("Narration exceeds video duration; revise audio explicitly")
    with TemporaryDirectory(prefix="soloforge_compose_", dir=output.parent) as tmp:
        root = Path(tmp)
        srt, rendered = root / "subs.srt", root / "final.mp4"
        count = (_write_srt(script, audio_duration, srt) if subtitle_cues is None
                 else _write_subtitle_cues(subtitle_cues, audio_duration, srt))
        style = (
            "PlayResX=720,PlayResY=1280,FontName=Noto Sans Thai,FontSize=40,"
            "PrimaryColour=&H00FFFFFF,OutlineColour=&H80000000,"
            "BackColour=&H50000000,BorderStyle=3,Outline=1,Shadow=0,"
            "Alignment=2,MarginL=34,MarginR=34,MarginV=110"
        )
        video_filter = (
            "scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,"
            f"subtitles=subs.srt:force_style='{style}',{ffmpeg_brand_filter()},format=yuv420p"
        )
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y", "-threads", "1",
             "-protocol_whitelist", "file,pipe",
             *(["-stream_loop", "-1"] if duration_policy == "voiceover" else []),
             "-i", str(base_video), "-protocol_whitelist", "file,pipe", "-i", str(narration),
             "-vf", video_filter, "-map", "0:v:0", "-map", "1:a:0",
             "-t", f"{target_duration:.6f}", "-c:v", "libx264", "-preset", "ultrafast",
             "-crf", "26", "-threads", "1", "-af", "aresample=48000,alimiter=limit=0.90,apad",
             "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", str(rendered)],
            cwd=root, check=True, capture_output=True, timeout=180,
        )
        video_out, audio_out = _probe_media(rendered, "video"), _probe_media(rendered, "audio")
        if (video_out.get("width") != 720 or video_out.get("height") != 1280
                or video_out.get("codec_name") != "h264" or audio_out.get("codec_name") != "aac"
                or abs(video_out["duration_sec"] - target_duration) > 0.15
                or abs(audio_out["duration_sec"] - target_duration) > 0.15):
            raise RuntimeError("Final media streams do not match render contract")
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file,pipe",
             "-i", str(rendered), "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"],
            check=True, capture_output=True, timeout=180,
        )
        if source_hashes != [hashlib.sha256(p.read_bytes()).hexdigest() for p in (base_video, narration)]:
            raise RuntimeError("Source media changed during rendering")
        # Exclusive publication prevents replacing an input/previous result on races.
        os.link(rendered, output)
    return {
        "status": "PASS", "render_version": RENDER_VERSION,
        "duration_policy": duration_policy, "audio_duration_sec": round(audio_duration, 3),
        "video_duration_sec": round(video_out["duration_sec"], 3),
        "output_audio_duration_sec": round(audio_out["duration_sec"], 3),
        "subtitle_segments": count, "subtitle_layout": "lower_third",
        "subtitle_timing": "supplied" if subtitle_cues is not None else "estimated",
        "review_required": True, "resolution": "720x1280",
        "render_profile": "EXPERIMENT_LOW_MEMORY", "ffmpeg_threads": 1,
        "audio_present": True, "audio_codec": audio_out["codec_name"],
        "duration_delta_sec": round(abs(video_out["duration_sec"] - target_duration), 3),
        "brand_applied": True, "brand_text": "SoloForge AI",
        "brand_stamp_version": BRAND_STAMP_VERSION, "brand_position": "bottom_right",
        "source_video_sha256": source_hashes[0], "source_audio_sha256": source_hashes[1],
        "output_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
    }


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


def _render_product_promo(source: Path, narration: Path | None, output: Path,
                          storyboard: dict[str, Any] | None) -> dict[str, Any]:
    """Local product profile of the shared compositor. No network or job I/O."""
    from PIL import Image, ImageOps
    source, output = Path(source).resolve(), Path(output).resolve()
    if not storyboard or storyboard.get("profile") != "product_promo_v1":
        raise ValueError("Approved product storyboard required")
    if output.exists() or output == source or output.suffix != ".mp4":
        raise ValueError("Output must be a new MP4")
    if source.stat().st_size > 20 * 1024 * 1024:
        raise ValueError("Product image exceeds 20 MiB")
    original_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    if original_hash != storyboard["source_sha256"]:
        raise ValueError("Product source hash changed")
    scenes = storyboard["scenes"]
    if [(s["start"], s["end"]) for s in scenes] != [(0, 3), (3, 11), (11, 15)]:
        raise ValueError("Invalid product scene timing")
    narration_hash = None
    if narration is not None:
        narration = Path(narration).resolve()
        if narration == output or narration.stat().st_size > 32 * 1024 * 1024:
            raise ValueError("Invalid local narration")
        if _probe_media(narration, "audio")["duration_sec"] > 15:
            raise ValueError("Narration exceeds approved 15 seconds")
        narration_hash = hashlib.sha256(narration.read_bytes()).hexdigest()
    with TemporaryDirectory(prefix="soloforge_promo_", dir=output.parent) as tmp:
        root = Path(tmp)
        with Image.open(source) as image:
            if image.width * image.height > 24_000_000 or image.width < 16 or image.height < 16:
                raise ValueError("Invalid product image dimensions")
            image.load()
            product = ImageOps.contain(ImageOps.exif_transpose(image).convert("RGBA"), (900, 1250))
            canvas = Image.new("RGB", (1080, 1920), "#171923")
            canvas.paste(product, ((1080-product.width)//2, (1920-product.height)//2), product)
            canvas.save(root / "canvas.png")
        # Copy is plain text, never an FFmpeg/ASS expression supplied by a caller.
        cues = []
        for scene in scenes:
            copy = str(scene["text"])
            if len(copy) > 240 or any(c in copy for c in "{}\\") or any(ord(c)<32 and c!='\n' for c in copy):
                raise ValueError("Invalid scene copy")
            cues.append(SubtitleCue(scene["start"], scene["end"], copy))
        _write_subtitle_cues(cues, 15, root / "subs.srt")
        # Trusted scene transitions, never caller-provided ASS markup.
        subtitle_path = root / "subs.srt"
        content = subtitle_path.read_text(encoding="utf-8")
        for cue in cues:
            content = content.replace("\n" + cue.text + "\n", "\n{\\fad(150,150)}" + cue.text + "\n")
        subtitle_path.write_text(content, encoding="utf-8")
        rendered = root / "final.mp4"
        # Zoom only the padded canvas (1.00..1.03), never the product beyond its safe box.
        filters = (
            "zoompan=z='1+0.03*on/449':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':"
            "d=450:s=1080x1920:fps=30,"
            "fade=t=in:st=0:d=0.2,fade=t=out:st=14.8:d=0.2,"
            "subtitles=subs.srt:force_style='FontName=Noto Sans Thai,FontSize=22,"
            "Alignment=2,MarginV=48,MarginL=24,MarginR=24,Outline=1',"
            + ffmpeg_brand_filter() + ",format=yuv420p"
        )
        audio_args = (["-protocol_whitelist", "file,pipe", "-i", str(narration)] if narration
                      else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"])
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
            "-protocol_whitelist", "file,pipe", "-i", str(root / "canvas.png"),
            *audio_args, "-vf", filters, "-map", "0:v:0", "-map", "1:a:0",
            "-t", "15", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
            "-threads", "1", "-filter_threads", "1", "-af", "apad,alimiter=limit=0.90",
            "-c:a", "aac", "-ar", "48000", "-movflags", "+faststart", str(rendered)
        ], cwd=root, check=True, capture_output=True, timeout=240)
        video = _probe_media(rendered, "video")
        if (video.get("width"), video.get("height"), video.get("codec_name"), video.get("pix_fmt")) != (1080, 1920, "h264", "yuv420p") or abs(video["duration_sec"]-15)>1/30:
            raise RuntimeError("Product promo media contract failed")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(rendered),
                        "-f", "null", "-"], check=True, capture_output=True, timeout=120)
        if hashlib.sha256(source.read_bytes()).hexdigest() != original_hash:
            raise RuntimeError("Source changed during rendering")
        if narration and hashlib.sha256(narration.read_bytes()).hexdigest() != narration_hash:
            raise RuntimeError("Narration changed during rendering")
        os.link(rendered, output)
    return {"profile": "product_promo_v1", "resolution": "1080x1920", "duration_sec": video["duration_sec"],
            "source_sha256": original_hash, "narration_sha256": narration_hash,
            "output_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
            "brand_applied": True, "brand_stamp_version": BRAND_STAMP_VERSION,
            "review_required": True, "provider_calls": 0, "publishing_calls": 0}
