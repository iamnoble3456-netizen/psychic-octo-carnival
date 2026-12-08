"""Finish pass: a light colour grade on every frame (all niches), applied to the picture BEFORE captions and header are drawn, so
text stays clean white / yellow.

- contrast: a gentle S-curve (CONTRAST of the way to a smoothstep curve), blacks and whites stay where they are
- saturation: SAT x the colour away from grey (Rec.601 luma)
- vignette: corners VIGNETTE darker, a soft radial falloff that starts outside the centre (VIG_START of the half-diagonal)
- no film grain: it turns into mud on flat cartoons after YouTube's compression

ENABLED: the human picked it from the A/B stills (2026-12-07). Style-1 videos (dark-traits) never get it.
"""
from functools import lru_cache

import numpy as np

ENABLED = True                                  # chosen by the human from the A/B stills, 2026-12-07
CONTRAST = 0.22
SAT = 1.10
VIGNETTE = 0.16
VIG_START = 0.45


@lru_cache(maxsize=1)
def _lut() -> np.ndarray:
    x = np.arange(256, dtype="float32") / 255
    s = x * x * (3 - 2 * x)
    return np.clip(np.round((x + (s - x) * CONTRAST) * 255), 0, 255).astype("uint8")


@lru_cache(maxsize=8)
def _vig(w: int, h: int) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w].astype("float32")
    r = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2)) / np.sqrt(2)          # 0 centre .. 1 corner
    k = np.clip((r - VIG_START) / (1 - VIG_START), 0, 1)
    return (1 - VIGNETTE * k * k * (3 - 2 * k))[..., None].astype("float32")


def grade(a: np.ndarray) -> np.ndarray:
    """uint8 RGB array -> graded uint8 RGB array (same shape)."""
    from PIL import Image
    return np.asarray(apply(Image.fromarray(a)))


@lru_cache(maxsize=8)
def _vig_img(w: int, h: int):
    from PIL import Image
    m = np.clip(np.round(_vig(w, h)[..., 0] * 255), 0, 255).astype("uint8")
    return Image.fromarray(np.repeat(m[..., None], 3, axis=2))


def apply(im):
    """PIL RGB image -> graded PIL image (a new one). Pillow's C ops: curve LUT, colour (blend with Rec.601 grey), vignette multiply."""
    from PIL import ImageChops, ImageEnhance
    im = im.convert("RGB").point(list(_lut()) * 3)
    im = ImageEnhance.Color(im).enhance(SAT)
    return ImageChops.multiply(im, _vig_img(*im.size))


def ab(im, label_a: str = "BEFORE", label_b: str = "AFTER"):
    """Side-by-side still for the human: the frame as it is, and graded."""
    from PIL import Image, ImageDraw, ImageFont
    a, b = im.convert("RGB"), apply(im)
    out = Image.new("RGB", (a.width * 2 + 20, a.height + 70), (16, 16, 16))
    out.paste(a, (0, 70)); out.paste(b, (a.width + 20, 70))
    d = ImageDraw.Draw(out)
    f = ImageFont.truetype("C:/Windows/Fonts/ariblk.ttf", 44)
    d.text((20, 10), label_a, font=f, fill=(255, 255, 255))
    d.text((a.width + 40, 10), label_b, font=f, fill=(255, 214, 64))
    return out
