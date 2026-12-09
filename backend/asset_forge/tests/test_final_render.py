from __future__ import annotations

from pathlib import Path
import hashlib
import socket
import subprocess
import urllib.request

import pytest
from PIL import Image

from backend import final_render, local_video
from backend.local_video import (
    SubtitleCue, _split_script, _write_srt, _write_subtitle_cues, render_local_video,
)


@pytest.fixture(autouse=True)
def no_external_execution(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Provider/network execution forbidden in offline compose tests")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    monkeypatch.setattr(final_render, "_supabase_request", forbidden)
    from backend import tts_service
    monkeypatch.setattr(tts_service, "synthesize_to_file_sync", forbidden)
    monkeypatch.setattr(tts_service, "synthesize_to_file", forbidden)


@pytest.fixture(scope="module")
def compose_media(tmp_path_factory):
    """Synthetic ten-second clip and tone narration; no real voice/provider."""
    root = tmp_path_factory.mktemp("compose inputs ' spaces")
    video, audio = root / "original.mp4", root / "narration.wav"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
        "color=black:s=180x320:r=10:d=10", "-vf",
        "drawbox=x=0:y=0:w=iw:h=40:color=red:t=fill:enable='gte(t,5)'",
        "-c:v", "libx264", "-threads", "1", "-pix_fmt", "yuv420p", str(video),
    ], check=True, capture_output=True)
    for name, duration in ((audio, 8), (root / "too-long.wav", 11)):
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
            f"sine=frequency=440:sample_rate=16000:duration={duration}", str(name),
        ], check=True, capture_output=True)
    return video, audio, root / "too-long.wav"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_local_compose_preserves_ten_second_video_and_resumes(compose_media, tmp_path):
    video, audio, _ = compose_media
    before = digest(video), digest(audio)
    cues = [SubtitleCue(0, 4, "เก็บขนสัตว์ได้ง่าย"), SubtitleCue(4, 8, "ใช้ซ้ำได้ทุกวัน")]
    results = []
    for name in ("first.mp4", "resumed.mp4"):
        output = tmp_path / name
        qa = render_local_video(video, audio, "", output, subtitle_cues=cues)
        assert qa["duration_policy"] == "preserve_video"
        assert qa["status"] == "PASS" and qa["review_required"] is True
        assert qa["subtitle_timing"] == "supplied" and qa["subtitle_segments"] == 2
        assert qa["audio_duration_sec"] == 8
        assert abs(qa["video_duration_sec"] - 10) < 0.15
        assert abs(qa["output_audio_duration_sec"] - 10) < 0.15
        assert qa["audio_codec"] == "aac" and qa["resolution"] == "720x1280"
        assert qa["source_video_sha256"] == before[0]
        assert qa["source_audio_sha256"] == before[1]
        assert qa["output_sha256"] == digest(output)
        results.append(output)
    assert (digest(video), digest(audio)) == before
    # Decode frames to check actual overlays and preservation of the late source frame.
    for second in (2, 9):
        frame = tmp_path / f"frame-{second}.png"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-ss", str(second), "-i", str(results[0]),
            "-frames:v", "1", "-threads", "1", str(frame),
        ], check=True, capture_output=True)
        with Image.open(frame) as image:
            assert image.size == (720, 1280)
            assert max(image.crop((400, 1180, 715, 1270)).convert("L").getextrema()) > 100
            if second == 2:
                assert max(image.crop((20, 1020, 700, 1180)).convert("L").getextrema()) > 100
            else:
                red, green, blue = image.convert("RGB").getpixel((100, 50))
                assert red > 150 and green < 50 and blue < 50


def test_duration_mismatch_preserves_original_and_existing_output(compose_media, tmp_path):
    video, _, long_audio = compose_media
    before = digest(video)
    output = tmp_path / "final.mp4"
    with pytest.raises(ValueError, match="Narration exceeds"):
        render_local_video(video, long_audio, "ทดสอบ", output)
    assert not output.exists() and digest(video) == before
    output.write_bytes(b"previous approved output")
    with pytest.raises(ValueError, match="new MP4"):
        render_local_video(video, long_audio, "ทดสอบ", output)
    assert output.read_bytes() == b"previous approved output"


def test_other_project_can_render_without_soloforge_brand(compose_media, tmp_path, monkeypatch):
    video, audio, _ = compose_media
    monkeypatch.setenv("SOLOFORGE_VIDEO_BRAND_FONT_SIZE", "unused-by-this-project")
    output = tmp_path / "other-project.mp4"
    qa = render_local_video(video, audio, "Example subtitle", output, apply_branding=False)
    assert qa["brand_applied"] is False
    assert "brand_text" not in qa and "brand_stamp_version" not in qa
    assert qa["output_sha256"] == digest(output)
    frame = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-ss", "9", "-i", str(output),
        "-vf", "crop=314:90:400:1180", "-frames:v", "1", "-pix_fmt", "gray",
        "-f", "rawvideo", "-",
    ], check=True, capture_output=True, timeout=30)
    assert len(frame.stdout) == 314 * 90
    assert max(frame.stdout) < 32


def test_inputs_cannot_be_output_and_missing_stream_is_rejected(compose_media, tmp_path):
    video, audio, _ = compose_media
    before = digest(video)
    with pytest.raises(ValueError, match="distinct"):
        render_local_video(video, audio, "ทดสอบ", video)
    with pytest.raises(ValueError, match="audio stream missing"):
        render_local_video(video, video, "ทดสอบ", tmp_path / "missing.mp4")
    assert digest(video) == before and not (tmp_path / "missing.mp4").exists()


def test_corrupt_input_cannot_produce_an_export(compose_media, tmp_path):
    video, audio, _ = compose_media
    corrupt = tmp_path / "corrupt.mp4"
    corrupt.write_bytes(b"not an MP4")
    with pytest.raises(subprocess.CalledProcessError):
        render_local_video(corrupt, audio, "ทดสอบ", tmp_path / "export.mp4")
    with pytest.raises(ValueError, match="video stream missing"):
        render_local_video(audio, audio, "ทดสอบ", tmp_path / "export.mp4")
    assert corrupt.read_bytes() == b"not an MP4" and not (tmp_path / "export.mp4").exists()


@pytest.mark.parametrize("fault", ["codec", "duration"])
def test_failed_output_qa_is_never_exported(compose_media, tmp_path, monkeypatch, fault):
    video, audio, _ = compose_media
    before = digest(video), digest(audio)
    probe = local_video._probe_media
    def invalid_output(path, kind):
        result = probe(path, kind)
        if path.name == "final.mp4" and kind == "audio":
            result["codec_name" if fault == "codec" else "duration_sec"] = "mp3" if fault == "codec" else 2
        return result
    monkeypatch.setattr(local_video, "_probe_media", invalid_output)
    output = tmp_path / "export.mp4"
    with pytest.raises(RuntimeError, match="render contract"):
        render_local_video(video, audio, "ทดสอบ", output)
    assert not output.exists() and (digest(video), digest(audio)) == before


@pytest.mark.parametrize("cues", [
    [], [SubtitleCue(0, 0, "zero")], [SubtitleCue(-1, 1, "negative")],
    [SubtitleCue(0, 9, "beyond narration")], [SubtitleCue(0, float("nan"), "nan")],
    [SubtitleCue(0, 4, "one"), SubtitleCue(3, 5, "overlap")],
    [SubtitleCue(0, 0.0001, "rounds to zero")], [SubtitleCue(0, 1, "line\n\ninjection")],
])
def test_invalid_subtitles_fail_before_writing(cues, tmp_path):
    path = tmp_path / "subs.srt"
    with pytest.raises(ValueError):
        _write_subtitle_cues(cues, 8, path)
    assert not path.exists()


def test_estimated_subtitles_never_create_zero_length_segments(tmp_path):
    path = tmp_path / "subs.srt"
    assert _write_srt("หนึ่ง\nสอง\nสาม\nสี่", 0.004, path) == 4
    assert path.read_text().count(" --> ") == 4
    assert "00:00:00,003 --> 00:00:00,004" in path.read_text()
    with pytest.raises(ValueError):
        _write_srt("หนึ่ง\nสอง", 0.001, path)


def test_decode_failure_does_not_publish_partial_output(compose_media, tmp_path, monkeypatch):
    video, audio, _ = compose_media
    before = digest(video), digest(audio)
    run = subprocess.run
    def fail_decode(args, **kwargs):
        if "null" in args:
            raise subprocess.CalledProcessError(1, args, stderr=b"fixture decode failure")
        return run(args, **kwargs)
    output = tmp_path / "failed.mp4"
    with monkeypatch.context() as scoped:
        scoped.setattr(local_video.subprocess, "run", fail_decode)
        with pytest.raises(subprocess.CalledProcessError):
            render_local_video(video, audio, "ทดสอบ", output)
    assert not output.exists() and (digest(video), digest(audio)) == before
    assert not list(tmp_path.glob("soloforge_compose_*"))
    qa = render_local_video(video, audio, "ทดสอบ", output)
    assert qa["status"] == "PASS" and qa["subtitle_timing"] == "estimated"


def test_legacy_voiceover_duration_is_explicit(compose_media, tmp_path):
    video, audio, _ = compose_media
    qa = render_local_video(video, audio, "ทดสอบ", tmp_path / "legacy.mp4", duration_policy="voiceover")
    assert abs(qa["video_duration_sec"] - 8) < 0.15
    assert qa["duration_policy"] == "voiceover"


def test_split_script_falls_back_to_short_chunks() -> None:
    chunks = _split_script("หนึ่ง สอง สาม สี่ ห้า หก เจ็ด แปด เก้า สิบ สิบเอ็ด")
    assert len(chunks) == 2
    assert chunks[0].startswith("หนึ่ง")


def test_write_srt_covers_audio_duration(tmp_path: Path) -> None:
    path = tmp_path / "subs.srt"
    count = _write_srt(
        "ประโยคหนึ่งสำหรับทดสอบ subtitle ประโยคสองสำหรับทดสอบเวลา",
        6.0,
        path,
    )
    content = path.read_text(encoding="utf-8")
    assert count >= 1
    assert "00:00:06,000" in content
    assert "ประโยค" in content


def test_split_script_preserves_thai_line_breaks() -> None:
    script = """ปัญหาไม่ได้อยู่ที่ Prompt อย่างเดียว
แต่เรายังไม่ได้ล็อกตัวตนของ Character ให้ชัด
ก่อนเปลี่ยนฉาก ต้องล็อกหน้า ผม รูปร่าง
รวมถึงจุดจำเฉพาะของตัวละคร
ฉากเปลี่ยนได้ แต่ Identity ควรยังเป็นคนเดิม"""
    chunks = _split_script(script)
    assert 5 <= len(chunks) <= 10
    assert all(len(chunk) <= 34 for chunk in chunks)


def test_job_scoped_render_claim_only_targets_requested_job(monkeypatch) -> None:
    from backend import final_render

    calls = []

    def fake_request(method, path, body=None, prefer=None, **kwargs):
        calls.append((method, path, body, prefer))
        if method == "GET":
            return [{
                "id": "job-1",
                "idea_flow_id": None,
                "script": "hello",
                "video_url": None,
                "audio_storage_path": "job-1/voice.mp3",
                "retry_count": 0,
                "content_package": {"asset_storage_path": "job-1/cover.png"},
            }]
        if method == "PATCH":
            return [{"id": "job-1", "status": "FINAL_RENDERING"}]
        raise AssertionError((method, path))

    monkeypatch.setattr(final_render, "_supabase_request", fake_request)

    claimed = final_render._claim_ready_job("job-1")

    assert claimed["status"] == "FINAL_RENDERING"
    assert "id=eq.job-1&status=eq.AUDIO_READY" in calls[0][1]
