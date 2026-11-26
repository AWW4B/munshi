"""Cleaning a photographed page with Pillow only (no NumPy, no OpenCV): every heavy step is a Pillow call that runs in C.

Steps, in order: decode (downscaling while decoding, EXIF rotation) -> grey -> flatten uneven light -> auto contrast ->
straighten (search small angles for the sharpest line profile) -> ink mask (Otsu threshold from the histogram).
Memory stays below about 60 MB for a 2000 px page.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, ImageStat

MAX_SIDE = 2000
MIN_SIDE = 1100
MAX_PIXELS = 80_000_000          # refuse decompression bombs; a 12 MP phone photo is far below this
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class ImageError(ValueError):
    """The bytes are not a picture Pillow can read (the message is safe to show)."""


@dataclass
class Quality:
    brightness: float = 128.0      # mean grey level of the photo before cleaning (0 black, 255 white)
    contrast: float = 0.0          # standard deviation of the grey level
    sharpness: float = 0.0         # variance of a Laplacian: low means blurry
    ink: float = 0.0               # fraction of the page that is ink


@dataclass
class Page:
    gray: Image.Image              # cleaned, straightened grey picture (what Tesseract reads and what the owner sees)
    ink: Image.Image               # same size, ink = 255, paper = 0
    angle: float = 0.0
    quality: Quality = field(default_factory=Quality)
    original_size: tuple[int, int] = (0, 0)


SUPPORTED = ("JPEG", "PNG", "WEBP", "BMP", "TIFF", "GIF", "MPO")


def check_header(data: bytes) -> tuple[int, int]:
    """Cheap check of an upload (only the header is read): is it a picture of a supported kind, and not absurdly large?"""
    try:
        img = Image.open(io.BytesIO(data))
        fmt, size = img.format, img.size
    except (OSError, ValueError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ImageError("This file is not a picture Munshi can open. Use a JPEG or PNG photo.") from exc
    if fmt not in SUPPORTED:
        raise ImageError("This kind of picture is not supported. Use a JPEG or PNG photo.")
    if size[0] * size[1] > MAX_PIXELS or min(size) < 16:
        raise ImageError("This picture is too large or too small to read.")
    return size


def decode(data: bytes, max_side: int = MAX_SIDE) -> Image.Image:
    """Bytes of a photo -> upright grey picture no larger than `max_side` on its long side."""
    try:
        img = Image.open(io.BytesIO(data))
        fmt = img.format
        if fmt not in SUPPORTED:
            raise ImageError("This kind of picture is not supported. Use a JPEG or PNG photo.")
        original = img.size
        if fmt == "JPEG":
            img.draft("L", (max_side, max_side))          # the decoder itself shrinks by 2, 4 or 8: far less memory
        img.load()
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            flat = Image.new("RGBA", img.size, (255, 255, 255, 255))
            img = Image.alpha_composite(flat, img)
        img = img.convert("L")
    except ImageError:
        raise
    except (OSError, ValueError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ImageError("This file is not a picture Munshi can open. Use a JPEG or PNG photo.") from exc
    long_side = max(img.size)
    if long_side > max_side:
        scale = max_side / long_side
        img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS)
    elif long_side < MIN_SIDE:                                # a small screenshot: enlarge so the letters are tall enough to read
        scale = MIN_SIDE / long_side
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.BICUBIC)
    img.info["original_size"] = original
    return img


def measure(gray: Image.Image) -> Quality:
    longest = max(gray.size)
    small = gray if longest <= 900 else gray.resize((round(gray.width * 900 / longest), round(gray.height * 900 / longest)), Image.BOX)
    stat = ImageStat.Stat(small)
    lap = small.filter(ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], scale=1, offset=128))
    return Quality(brightness=stat.mean[0], contrast=stat.stddev[0], sharpness=ImageStat.Stat(lap).var[0])


def flatten_light(gray: Image.Image) -> Image.Image:
    """Remove shadows and a darker corner: estimate the paper colour (a big maximum filter of a tiny copy), then keep only what is darker than it."""
    w, h = gray.size
    k = 8
    tiny = gray.resize((max(1, w // k), max(1, h // k)), Image.BOX)
    paper = tiny.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(4)).resize((w, h), Image.BILINEAR)
    ink = ImageChops.subtract(paper, gray)                    # how much darker than the paper each pixel is
    top = max(60, _percentile(ink, 0.995))                    # the darkest strokes become really black, but a blank page stays white
    ink = ink.point([min(255, int(v * 255 / top)) for v in range(256)])
    return ImageChops.invert(ink)


def _percentile(img: Image.Image, fraction: float) -> int:
    hist = img.histogram()
    total, run = sum(hist), 0
    for value, count in enumerate(hist):
        run += count
        if run >= total * fraction:
            return value
    return 255


def otsu(hist: list[int]) -> int:
    """The threshold that best separates two groups of grey levels (maximum between-class variance)."""
    total = sum(hist)
    if not total:
        return 128
    sum_all = sum(i * c for i, c in enumerate(hist))
    best_t, best_var, weight_b, sum_b = 128, -1.0, 0, 0
    for t in range(256):
        weight_b += hist[t]
        if not weight_b:
            continue
        weight_f = total - weight_b
        if not weight_f:
            break
        sum_b += t * hist[t]
        mean_b, mean_f = sum_b / weight_b, (sum_all - sum_b) / weight_f
        var = weight_b * weight_f * (mean_b - mean_f) ** 2
        if var > best_var:
            best_var, best_t = var, t
    return best_t


def ink_mask(gray: Image.Image, threshold: int | None = None) -> Image.Image:
    t = otsu(gray.histogram()) if threshold is None else threshold
    t = min(t, 200)       # a clean white page must not produce noise: ink is clearly darker than paper
    return gray.point([255 if v <= t else 0 for v in range(256)])


def _sharpness(ink: Image.Image) -> float:
    p = ink.resize((1, ink.height), Image.BOX).tobytes()
    return float(sum((p[i] - p[i - 1]) ** 2 for i in range(1, len(p))))


def find_skew(ink: Image.Image, limit: float = 6.0) -> float:
    """The rotation (degrees, counter-clockwise positive) that makes the text lines horizontal: the angle whose row profile is sharpest."""
    scale = 600 / max(ink.size)
    small = ink.resize((max(1, round(ink.width * scale)), max(1, round(ink.height * scale))), Image.BOX) if scale < 1 else ink
    if ImageStat.Stat(small).mean[0] < 0.5:
        return 0.0                                            # a blank page has no direction

    def score(angle: float) -> float:
        return _sharpness(small.rotate(angle, resample=Image.BILINEAR, fillcolor=0))

    best_angle, best = 0.0, score(0.0)
    angle = -limit
    while angle <= limit + 1e-9:
        s = score(angle)
        if s > best * 1.0005:
            best, best_angle = s, angle
        angle += 0.5
    for step in (0.25, 0.1):
        for cand in (best_angle - step, best_angle + step):
            s = score(cand)
            if s > best:
                best, best_angle = s, cand
    return round(best_angle, 2) if abs(best_angle) >= 0.2 else 0.0


def prepare(data: bytes, max_side: int = MAX_SIDE) -> Page:
    """Decode, clean, straighten. The result is what every later step looks at."""
    gray = decode(data, max_side)
    original = gray.info.get("original_size", gray.size)
    quality = measure(gray)
    flat = ImageOps.autocontrast(flatten_light(gray), cutoff=1)
    ink = ink_mask(flat)
    angle = find_skew(ink)
    if angle:
        flat = flat.rotate(angle, resample=Image.BICUBIC, fillcolor=255)
        ink = ink_mask(flat)
    quality.ink = ImageStat.Stat(ink).mean[0] / 255
    return Page(gray=flat, ink=ink, angle=angle, quality=quality, original_size=original)


# ---------------------------------------------------------------- ruled lines
_RUN = re.compile(rb"\xff+(?:\x00\xff+)*")


def _long_runs(ink: Image.Image, min_frac: float, block: int = 6, cover: int = 115) -> list[tuple[int, int, int]]:
    """Rows of `ink` that hold a long, nearly unbroken dark run: (y, x_start, x_end) in pixels, one per qualifying row."""
    w, h = ink.size
    bw = max(1, w // block)
    small = ink.resize((bw, h), Image.BOX).point([255 if v >= cover else 0 for v in range(256)])
    data = small.tobytes()
    need = max(3, int(bw * min_frac))
    found = []
    for y in range(h):
        row = data[y * bw:(y + 1) * bw]
        if row.count(b"\xff") < need:
            continue
        best = max(_RUN.finditer(row), key=lambda m: m.end() - m.start(), default=None)
        if best and best.end() - best.start() >= need:
            found.append((y, best.start() * block, best.end() * block))
    return found


def _group(rows: list[tuple[int, int, int]], max_thick: int) -> list[dict]:
    groups, current = [], []
    for item in rows:
        if current and item[0] - current[-1][0] > 2:
            groups.append(current)
            current = []
        current.append(item)
    if current:
        groups.append(current)
    out = []
    for g in groups:
        thick = g[-1][0] - g[0][0] + 1
        if thick > max_thick:
            continue
        out.append({"at": (g[0][0] + g[-1][0]) / 2, "thick": thick, "start": min(i[1] for i in g), "end": max(i[2] for i in g)})
    return out


def find_rules(ink: Image.Image) -> dict:
    """Ruled lines: {'h': [{at, thick, start, end}], 'v': [{at, ...}]}; h: at=y, start/end along x. v: at=x, start/end along y. Hand-drawn lines count too."""
    w, h = ink.size
    horizontal = _group(_long_runs(ink, 0.30), max(10, h // 60))
    rotated = _group(_long_runs(ink.transpose(Image.ROTATE_90), 0.18), max(10, w // 60))
    # ROTATE_90 turns the picture counter-clockwise: pixel (x, y) lands at (y, w-1-x), so a row of the rotated picture is the
    # original column w-1-y, and the position along it is the original y.
    vertical = [{"at": w - 1 - line["at"], "thick": line["thick"], "start": line["start"], "end": line["end"]} for line in rotated]
    vertical.sort(key=lambda r: r["at"])
    return {"h": horizontal, "v": vertical}


def erase_vertical_rules(gray: Image.Image, ink: Image.Image, rules: dict) -> tuple[Image.Image, Image.Image]:
    """Paint over long vertical lines (they make the reader invent '|' characters); letters beside them are untouched."""
    if not rules["v"]:
        return gray, ink
    g, i = gray.copy(), ink.copy()
    dg, di = ImageDraw.Draw(g), ImageDraw.Draw(i)
    for line in rules["v"]:
        half = line["thick"] / 2 + 1
        box = (line["at"] - half, line["start"], line["at"] + half, line["end"])
        dg.rectangle(box, fill=255)
        di.rectangle(box, fill=0)
    return g, i


def to_jpeg(gray: Image.Image, max_side: int = 1600, quality: int = 72) -> bytes:
    img = gray
    if max(img.size) > max_side:
        scale = max_side / max(img.size)
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=quality, optimize=True)
    return out.getvalue()
