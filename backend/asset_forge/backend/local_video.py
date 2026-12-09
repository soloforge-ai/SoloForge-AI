"""Render trusted local media with FFmpeg from any project."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from typing import Any, Literal, Sequence

from .branding import BRAND_STAMP_VERSION, BRAND_TEXT, ffmpeg_brand_filter

RENDER_VERSION = "final_render_v0.5_local_compose"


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
    apply_branding: bool = True,
    expected_narration_sha256: str | None = None,
) -> dict[str, Any]:
    """Shared local FFmpeg engine; no provider, storage, job or authorization I/O.

    preserve_video pads shorter narration with silence and rejects longer audio.
    voiceover explicitly retains the legacy loop/trim behavior for worker jobs.
    Technical PASS never attests speech alignment or grants execution authority.
    Inputs are local trusted files; output must be a new path. Failed renders
    leave inputs and previous outputs intact and can be resumed with a new path.
    Other projects can opt out of the SoloForge brand. The product profile can
    require narration to match the hash in its approved brief.
    """
    if profile == "product_promo_v1":
        return _render_product_promo(
            base_video, narration, output, storyboard,
            apply_branding=apply_branding,
            expected_narration_sha256=expected_narration_sha256,
        )
    if profile != "legacy" or narration is None:
        raise ValueError("Unknown profile or missing legacy narration")
    if expected_narration_sha256 is not None:
        raise ValueError("An approved narration hash requires the product profile")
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
        filters = [
            "scale=720:1280:force_original_aspect_ratio=increase", "crop=720:1280",
            f"subtitles=subs.srt:force_style='{style}'",
        ]
        if apply_branding:
            filters.append(ffmpeg_brand_filter())
        filters.append("format=yuv420p")
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y", "-threads", "1",
             "-protocol_whitelist", "file,pipe",
             *(["-stream_loop", "-1"] if duration_policy == "voiceover" else []),
             "-i", str(base_video), "-protocol_whitelist", "file,pipe", "-i", str(narration),
             "-vf", ",".join(filters), "-map", "0:v:0", "-map", "1:a:0",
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
        output_hash = hashlib.sha256(rendered.read_bytes()).hexdigest()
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
        "brand_applied": apply_branding,
        **({"brand_text": BRAND_TEXT, "brand_stamp_version": BRAND_STAMP_VERSION,
            "brand_position": "bottom_right"} if apply_branding else {}),
        "source_video_sha256": source_hashes[0], "source_audio_sha256": source_hashes[1],
        "output_sha256": output_hash,
    }


def _render_product_promo(
    source: Path, narration: Path | None, output: Path,
    storyboard: dict[str, Any] | None, *,
    apply_branding: bool, expected_narration_sha256: str | None,
) -> dict[str, Any]:
    """Local product profile of the shared compositor. No network or job I/O."""
    from PIL import Image, ImageOps
    source, output = Path(source).resolve(), Path(output).resolve()
    if not storyboard or storyboard.get("profile") != "product_promo_v1":
        raise ValueError("Approved product storyboard required")
    if output.exists() or output == source or output.suffix != ".mp4":
        raise ValueError("Output must be a new MP4")
    with source.open("rb") as stream:
        source_data = stream.read(20 * 1024 * 1024 + 1)
    if len(source_data) > 20 * 1024 * 1024:
        raise ValueError("Product image exceeds 20 MiB")
    original_hash = hashlib.sha256(source_data).hexdigest()
    if original_hash != storyboard["source_sha256"]:
        raise ValueError("Product source hash changed")
    scenes = storyboard["scenes"]
    if [(s["start"], s["end"]) for s in scenes] != [(0, 3), (3, 11), (11, 15)]:
        raise ValueError("Invalid product scene timing")
    narration_hash = None
    with TemporaryDirectory(prefix="soloforge_promo_", dir=output.parent) as tmp:
        root = Path(tmp)
        narration_snapshot = None
        if narration is not None:
            narration = Path(narration).resolve()
            if narration == output:
                raise ValueError("Output must be distinct from narration")
            with narration.open("rb") as stream:
                narration_data = stream.read(32 * 1024 * 1024 + 1)
            if len(narration_data) > 32 * 1024 * 1024:
                raise ValueError("Narration exceeds 32 MiB")
            narration_hash = hashlib.sha256(narration_data).hexdigest()
            narration_snapshot = root / "narration"
            narration_snapshot.write_bytes(narration_data)
        if expected_narration_sha256 is not None and narration_hash != expected_narration_sha256:
            raise ValueError("Approved narration hash changed")
        if narration_snapshot and _probe_media(narration_snapshot, "audio")["duration_sec"] > 15:
            raise ValueError("Narration exceeds approved 15 seconds")
        # Decode the exact bytes verified above, even if the original paths change.
        with Image.open(BytesIO(source_data)) as image:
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
        filters = [
            "zoompan=z='1+0.03*on/449':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':"
            "d=450:s=1080x1920:fps=30",
            "fade=t=in:st=0:d=0.2", "fade=t=out:st=14.8:d=0.2",
            "subtitles=subs.srt:force_style='FontName=Noto Sans Thai,FontSize=22,"
            "Alignment=2,MarginV=48,MarginL=24,MarginR=24,Outline=1'",
        ]
        if apply_branding:
            filters.append(ffmpeg_brand_filter())
        filters.append("format=yuv420p")
        audio_args = (["-protocol_whitelist", "file,pipe", "-i", str(narration_snapshot)] if narration_snapshot
                      else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"])
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
            "-protocol_whitelist", "file,pipe", "-i", str(root / "canvas.png"),
            *audio_args, "-vf", ",".join(filters), "-map", "0:v:0", "-map", "1:a:0",
            "-t", "15", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
            "-threads", "1", "-filter_threads", "1", "-af", "apad,alimiter=limit=0.90",
            "-c:a", "aac", "-ar", "48000", "-movflags", "+faststart", str(rendered)
        ], cwd=root, check=True, capture_output=True, timeout=240)
        video = _probe_media(rendered, "video")
        if (video.get("width"), video.get("height"), video.get("codec_name"), video.get("pix_fmt")) != (1080, 1920, "h264", "yuv420p") or abs(video["duration_sec"]-15)>1/30:
            raise RuntimeError("Product promo media contract failed")
        audio = _probe_media(rendered, "audio")
        if audio.get("codec_name") != "aac" or abs(audio["duration_sec"] - 15) > 0.15:
            raise RuntimeError("Product promo audio contract failed")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(rendered),
                        "-f", "null", "-"], check=True, capture_output=True, timeout=120)
        with source.open("rb") as stream:
            source_changed = source_data != stream.read(len(source_data) + 1)
        if source_changed:
            raise RuntimeError("Source changed during rendering")
        if narration_snapshot:
            with narration.open("rb") as stream:
                if narration_data != stream.read(len(narration_data) + 1):
                    raise RuntimeError("Narration changed during rendering")
        output_hash = hashlib.sha256(rendered.read_bytes()).hexdigest()
        os.link(rendered, output)
    return {"profile": "product_promo_v1", "resolution": "1080x1920", "duration_sec": video["duration_sec"],
            "source_sha256": original_hash, "narration_sha256": narration_hash,
            "output_sha256": output_hash,
            "brand_applied": apply_branding,
            **({"brand_stamp_version": BRAND_STAMP_VERSION} if apply_branding else {}),
            "review_required": True, "provider_calls": 0, "publishing_calls": 0}
