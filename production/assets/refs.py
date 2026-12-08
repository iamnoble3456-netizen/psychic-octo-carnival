"""Inputs every animation provider needs: the character's reference picture and a motion clip for a catalog item."""
from pathlib import Path

import numpy as np
from PIL import Image

from config import settings as S
from production.assets import catalog

TMP = S.WORK / "assets_tmp"
MOTION = S.ROOT / "assets" / "raw" / "motion"      # reference motion clips (text-to-video), kept: they can drive any provider later
GREEN = (0, 255, 0)


def ref_image(char: str, bg: tuple[int, int, int] = GREEN, size: tuple[int, int] = (720, 1280), fill: float = 0.82) -> Path:
    """The character's idle pose, full body, centred on a flat background in a 9:16 frame (what Viggle / Wan Animate expect)."""
    _, p = catalog.resolve(char, "idle")
    fig = Image.open(p).convert("RGBA")
    a = np.asarray(fig)[..., 3]
    ys, xs = np.where(a > 100)
    fig = fig.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    k = min(size[1] * fill / fig.height, size[0] * 0.9 / fig.width)
    fig = fig.resize((round(fig.width * k), round(fig.height * k)), Image.LANCZOS)
    can = Image.new("RGB", size, bg)
    x = (size[0] - fig.width) // 2
    y = size[1] - fig.height - round(size[1] * 0.06)
    can.paste(fig, (x, y), fig)
    TMP.mkdir(parents=True, exist_ok=True)
    out = TMP / f"ref_{char}_{'-'.join(map(str, bg))}.png"
    can.save(out)
    return out


def motion_clip(item_id: str) -> Path | None:
    """A reference motion clip already made for this item (any character can use it)."""
    for ext in (".mp4", ".webm", ".mov"):
        f = MOTION / f"{item_id}{ext}"
        if f.exists():
            return f
    return None
