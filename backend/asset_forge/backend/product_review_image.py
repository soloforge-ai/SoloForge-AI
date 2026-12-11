"""Compose a grounded product brief using the original photo and local typography."""

import ctypes
from functools import lru_cache
from io import BytesIO
from itertools import groupby
from pathlib import Path
import re
import unicodedata

from PIL import Image, ImageDraw, ImageFont, ImageOps, features

from .branding import BRAND_TEXT


class ReviewRendererUnavailable(RuntimeError):
    pass


_FONT_DIR = Path("/usr/share/fonts")
_PRICE = re.compile(
    r"ราคา|บาท|สตางค์|เยน|ดอลลาร์|ยูโร|หยวน|฿|[$€£¥₩₹]"
    r"|\b(?:price|pricing|thb|usd|eur|gbp|jpy|cny|krw|inr|baht|cost|shipping fee)\b",
    re.I,
)
_THAI = re.compile(r"[\u0e00-\u0e7f]")


@lru_cache
def _thai_breaker():
    try:
        fn = ctypes.CDLL("libthai.so.0").th_brk
    except (OSError, AttributeError) as exc:
        raise ReviewRendererUnavailable("Thai line breaking is unavailable") from exc
    fn.argtypes = (ctypes.c_char_p, ctypes.POINTER(ctypes.c_int), ctypes.c_size_t)
    fn.restype = ctypes.c_int
    return fn


@lru_cache
def _face(family, size, weight):
    name = f"{family}-{weight}.ttf"
    primary = _FONT_DIR / "truetype/noto" / name
    path = primary if primary.is_file() else next(_FONT_DIR.rglob(name), None)
    if path is None or not features.check_feature("raqm"):
        raise ReviewRendererUnavailable("Noto Sans Thai with RAQM is required")
    return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.RAQM)


class _ReviewFont:
    def __init__(self, size, weight):
        self.size = size
        self.thai = _face("NotoSansThai", size, weight)
        self.latin = _face("NotoSans", size, weight)

    def _runs(self, text):
        for thai, chars in groupby(text, key=lambda char: bool(_THAI.match(char))):
            yield self.thai if thai else self.latin, "".join(chars), "th" if thai else "en"

    def getlength(self, text):
        return sum(face.getlength(run, language=language) for face, run, language in self._runs(text))

    def draw(self, draw, x, top, text, fill):
        for face, run, language in self._runs(text):
            draw.text((x, top + self.size), run, font=face, fill=fill, anchor="ls", language=language)
            x += face.getlength(run, language=language)


@lru_cache
def _font(size, weight):
    return _ReviewFont(size, weight)


def _wrap(text, font, width, max_lines):
    def fits(value):
        return font.getlength(value) <= width

    boundaries = {match.end() for match in re.finditer(r"\s+", text)}
    if _THAI.search(text):
        offsets = (ctypes.c_int * len(text))()
        count = _thai_breaker()(text.encode("tis-620", errors="replace"), offsets, len(text))
        boundaries.update(offsets[:count])
    boundaries.add(len(text))
    lines, start, last = [], 0, 0
    for stop in sorted(boundaries):
        if fits(text[start:stop].strip()):
            last = stop
            continue
        if last > start and len(lines) < max_lines - 1:
            lines.append(text[start:last].strip())
            start = last
            if fits(text[start:stop].strip()):
                last = stop
                continue
        remainder = text[start:].strip()
        while remainder and not fits(remainder + "…"):
            remainder = remainder[:-1].rstrip()
            while remainder and (unicodedata.category(remainder[-1]).startswith("M")
                                 or remainder[-1] in "เแโใไ"):
                remainder = remainder[:-1]
        return lines + [remainder + "…"]
    return lines + [text[start:].strip()]


def _supported_copy(title, facts, no_price):
    def permitted(value):
        if not value or not value.strip():
            return False
        normalized = unicodedata.normalize("NFKC", value)
        return not (no_price and (
            _PRICE.search(normalized) or re.fullmatch(r"[\d,.\s]+", normalized)
            or any(unicodedata.category(char) == "Sc" for char in normalized)
        ))

    title = " ".join(title.split()) if permitted(title) else "สรุปข้อมูลสินค้า"
    title = title or "สรุปข้อมูลสินค้า"
    facts = list(dict.fromkeys(" ".join(fact.text.split()) for fact in facts
                              if fact.evidence.strip() and permitted(fact.text)))[:3]
    return title, facts


def render_product_review(photo, *, title, facts, no_price):
    title, facts = _supported_copy(title, facts, no_price)
    heading, label, body = _font(52, "Bold"), _font(30, "Bold"), _font(32, "Regular")
    canvas = Image.new("RGBA", (1080, 1080), "#F8F5F0")
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, 1080, 211), fill="#17131A")
    label.draw(draw, 60, 27, "รีวิวสินค้า", "#C9CFE2")
    for i, line in enumerate(_wrap(title, heading, 960, 2)):
        heading.draw(draw, 60, 76 + i * 55, line, "#F8F5F0")

    with Image.open(BytesIO(photo)) as image:
        fitted = ImageOps.contain(ImageOps.exif_transpose(image).convert("RGBA"), (956, 510))
    canvas.alpha_composite(fitted, ((1080 - fitted.width) // 2, 229 + (510 - fitted.height) // 2))

    if facts:
        draw.line((60, 758, 1020, 758), fill="#CCD0DD", width=2)
        label.draw(draw, 60, 779, "ข้อมูลจากต้นฉบับ", "#28345C")
        y = 827
        for fact in facts:
            draw.ellipse((62, y + 15, 70, y + 23), fill="#28345C")
            for line in _wrap(fact, body, 690, 2):
                body.draw(draw, 87, y, line, "#17131A")
                y += 35
            y += 5

    brand = _font(24, "Bold")
    left = 1020 - brand.getlength(BRAND_TEXT) - 34
    draw.rounded_rectangle((left, 991, 1020, 1044), radius=12, fill="#28345C")
    brand.draw(draw, left + 17, 1002, BRAND_TEXT, "#F8F5F0")
    output = BytesIO()
    canvas.convert("RGB").save(output, "PNG")
    data = output.getvalue()
    with Image.open(BytesIO(data)) as checked:
        checked.verify()
    return data
