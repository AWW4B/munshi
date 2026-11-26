"""Is a stretch of a page crossed out? A pen stroke through writing is a dark line that (unlike any letter) runs unbroken across the gaps
between words, stays thin, and may tilt a little. Letters, even joined Urdu ones, break at spaces; a strike does not."""

from __future__ import annotations

from PIL import Image


def struck(ink: Image.Image, x0: float, x1: float, y0: float, y1: float, *, cover: float = 0.8, needed: float = 0.9) -> bool:
    """True when a thin dark line crosses the box (x0..x1, y0..y1) from end to end. `ink` has ink = 255.

    The box is the middle band of the text. It is cut into short segments: in each, the best scan line must be at least `cover` dark,
    the line must be thin, and its height may drift only slowly from segment to segment (a hand-drawn stroke is never perfectly level).
    `needed` of the segments (the box is padded a little on both sides, where the stroke usually runs on) must pass.
    """
    width, height = ink.size
    pad = max(8, int((x1 - x0) * 0.03))
    a, b = max(0, int(x0) - pad), min(width, int(x1) + pad)
    top, bottom = max(0, int(y0)), min(height, int(y1) + 1)
    span, rows = b - a, bottom - top
    if span < 24 or rows < 3:
        return False
    seg = max(10, min(36, span // 5))
    count = max(1, span // seg)
    data = ink.crop((a, top, b, bottom)).tobytes()
    centers: list[float] = []
    thickest = 0
    for s in range(count):
        xa, xb = s * seg, span if s == count - 1 else (s + 1) * seg
        size = xb - xa
        dark = [y for y in range(rows) if data[y * span + xa:y * span + xb].count(255) >= cover * size]
        if not dark:
            continue
        centers.append(sum(dark) / len(dark))
        thickest = max(thickest, len(dark))
    if len(centers) < needed * count or count < 3:
        return False
    if thickest > max(4, 0.55 * rows):                       # a filled blob or a very bold word, not a stroke
        return False
    if max(centers) - min(centers) > 0.7 * rows:
        return False
    return all(abs(centers[i] - centers[i - 1]) <= 0.35 * rows + 2 for i in range(1, len(centers)))
