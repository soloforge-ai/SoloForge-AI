"""Bounded, local transcription of a user-supplied product screenshot."""

from io import BytesIO
import os
import subprocess

from PIL import Image, ImageOps


def transcribe_product_screenshot(data: bytes) -> str:
    with Image.open(BytesIO(data)) as image:
        readable = ImageOps.exif_transpose(image).convert("RGB")
        readable.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        prepared = BytesIO()
        readable.save(prepared, "PNG")
    try:
        env = {key: os.environ[key] for key in ("PATH", "LANG", "TESSDATA_PREFIX") if key in os.environ}
        result = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", "tha+eng", "--psm", "6"],
            input=prepared.getvalue(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            check=True, timeout=8, env={**env, "OMP_THREAD_LIMIT": "1"},
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.decode("utf-8", errors="replace").strip()[:1600]
