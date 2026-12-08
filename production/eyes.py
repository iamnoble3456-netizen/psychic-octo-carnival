"""Blinks for the drawn characters: an eyelid in skin colour with an ink lash line, drawn by code over each eye.

The eyes are found like the mouths (production/rig.py): two eye boxes read ONCE by eye on the idle pose from a 4x gridded crop
(SEED, 2026-12-07), then the pair is found in every other pose by template match (teacher2.match_moustache works on any face part).
A pose whose eyes are drawn shut, squinting, covered or turned away is listed in NO_BLINK after looking at it, and never blinks.

lid(char, pose, t, closed) -> RGBA layer the size of the pose (None when open / no blink).
blink_track(n_frames, fps, seed) -> closedness per frame: a blink every 2.5-5 s, sometimes a double blink, 4 frames each.
"""
import random
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

LASH = (46, 33, 28)                  # the sheets' ink colour
SHAPE = [0.5, 1.0, 1.0, 0.5]         # closedness over the 4 frames of one blink
MIN_MATCH = 0.5
# idle pose: (pair box searched for, left eye, right eye) in the idle sprite's pixels
SEED = {
# and the INSIDE of each glasses lens (cx, cy, rx, ry): the lid fills the lens above the lash line, so no lash or iris tip that
# touches the rim is left showing (Marie's dark lashes join her rims)
    "prof": {"pose": "idle", "pair": (148, 218, 302, 272), "eyes": ((158, 228, 208, 266), (245, 229, 293, 262)),   # teacher2 idle
             "lenses": ((180.5, 251.5, 26.5, 24.5), (273.5, 253.0, 26.0, 25.5))},
    "marie": {"pose": "idle", "pair": (136, 168, 264, 222), "eyes": ((145, 181, 182, 215), (229, 176, 256, 211)),
              "lenses": ((163.5, 203.0, 28.5, 29.0), (243.5, 195.0, 21.5, 29.0))},
}
# eyes drawn shut, squinting or winking, or not eyes at all (eureka's stars): they stay as drawn (looked at 2026-12-07)
NO_BLINK = {"prof": {"think2", "laugh", "wave2"},
            "marie": {"cheer", "clap", "eureka", "flask", "giggle", "giggle_run", "jump_2", "mug_sip", "phone_4", "run_1", "run_3",
                      "run_4", "sneak", "jump_1", "phone_ear", "phone_5", "test_tube", "wave_big", "wave_both", "wink_thumb"}}


def _idle(char: str) -> np.ndarray:
    return np.array(_img(char, SEED[char]["pose"]))


@lru_cache(maxsize=256)
def _img(char: str, pose: str) -> Image.Image:
    if char == "prof":
        from production import profpose
        return profpose.img(pose).convert("RGBA")             # teacher2 sprites and the newer assets/rig/prof stills
    from production.assets import catalog
    return Image.open(catalog.RIG / char / f"{pose}.png").convert("RGBA")


@lru_cache(maxsize=256)
def find(char: str, pose: str) -> tuple:
    """((eye box, skin rgb), (eye box, skin rgb)) for the pose, or () when it must not blink."""
    if pose in NO_BLINK.get(char, ()):
        return ()
    from production import teacher2
    sd = SEED[char]
    t = np.array(_img(char, pose))
    if pose == sd["pose"]:
        box, score = sd["pair"], 1.0
    else:
        box, score = teacher2.match_moustache(t, _idle(char), sd["pair"], scales=(0.85, 0.9, 0.95, 1.0, 1.05, 1.1))
    if box is None or score < MIN_MATCH:
        return ()
    px0, py0, px1, py1 = sd["pair"]
    k = (box[2] - box[0]) / (px1 - px0)
    out = []
    for (ex0, ey0, ex1, ey1), (lx, ly, rx, ry) in zip(sd["eyes"], sd["lenses"]):
        b = (round(box[0] + (ex0 - px0) * k), round(box[1] + (ey0 - py0) * k),
             round(box[0] + (ex1 - px0) * k), round(box[1] + (ey1 - py0) * k))
        lens = (box[0] + (lx - px0) * k, box[1] + (ly - py0) * k, rx * k, ry * k)
        out.append((b, lens))
    return tuple(out)


def _skin(t: np.ndarray, b) -> tuple:
    """Skin colour right under the eye (inside the lens)."""
    x0, y0, x1, y1 = b
    h = y1 - y0
    reg = t[y1 + 1: y1 + max(3, h // 3), x0 + (x1 - x0) // 5: x1 - (x1 - x0) // 5, :3].reshape(-1, 3).astype("int32")
    sk = reg[(reg[:, 0] > 150) & (reg[:, 0] - reg[:, 2] > 30)]
    return tuple(int(v) for v in np.median(sk if len(sk) > 5 else reg, axis=0))


SS = 4                               # supersampling for a smooth lid edge and lash line


def lid(char: str, pose: str, closed: float) -> Image.Image | None:
    """Eyelid layer (RGBA, the pose's size) closing `closed` (0..1) of the way; None when open or the pose does not blink.
    The lid is the skin right around the eye (ring median), feathered, never over the dark glasses rim; its lower edge is an ink
    lash line that ends, when shut, at 85 % of the eye height, curving down like a closed cartoon eye."""
    if closed <= 0.02:
        return None
    eyes = find(char, pose)
    if not eyes:
        return None
    img = _img(char, pose)
    W, H = img.size
    t = np.asarray(img)
    lum = t[..., :3].astype("int32") @ np.array([299, 587, 114]) // 1000
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for (x0, y0, x1, y1), (lcx, lcy, lrx, lry) in eyes:
        w, h = x1 - x0, y1 - y0
        bx0, by0 = int(min(x0, lcx - lrx) - 3), int(min(y0, lcy - lry) - 3)
        bx1, by1 = int(max(x1, lcx + lrx) + 4), int(max(y1, lcy + lry) + 4)
        bw, bh = bx1 - bx0, by1 - by0
        c = min(1.0, closed)
        edge = (y0 - by0) + h * 0.85 * c                          # lid edge, local coords
        sag = h * 0.14 * c
        ex0, ex1 = (x0 - bx0) + w * 0.02, (x1 - bx0) - w * 0.02
        curve = lambda x: edge + sag * (1 - ((2 * (x - ex0) / (ex1 - ex0)) - 1) ** 2)
        cx, cy = lcx - bx0, lcy - by0
        m = Image.new("L", (bw * SS, bh * SS), 0)
        ImageDraw.Draw(m).ellipse([(cx - lrx + 1) * SS, (cy - lry + 1) * SS, (cx + lrx - 1) * SS, (cy + lry - 1) * SS], fill=255)
        lens_m = np.asarray(m.resize((bw, bh), Image.LANCZOS)).astype("float32")
        poly = [(-1, -1), (bw + 1, -1), (bw + 1, curve(ex1))] + [(x, curve(x)) for x in np.linspace(ex1, ex0, 24)] + [(-1, curve(ex0))]
        cut = Image.new("L", (bw * SS, bh * SS), 0)
        ImageDraw.Draw(cut).polygon([(x * SS, y * SS) for x, y in poly], fill=255)
        cut_m = np.asarray(cut.resize((bw, bh), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.6))).astype("float32")
        reg = t[max(0, by0):by1, max(0, bx0):bx1]
        if reg.shape[:2] != (bh, bw):
            continue
        m = np.minimum(np.minimum(lens_m, cut_m), reg[..., 3].astype("float32"))
        # the skin: inside the lens, outside the eye, skin-coloured pixels only
        yy, xx = np.mgrid[0:bh, 0:bw]
        ecx, ecy, erx, ery = (ex0 + ex1) / 2, (y0 - by0 + y1 - by0) / 2, (ex1 - ex0) / 2, h / 2
        r_eye = ((xx - ecx) / erx) ** 2 + ((yy - ecy) / ery) ** 2
        r_lens = ((xx - cx) / lrx) ** 2 + ((yy - cy) / lry) ** 2
        rgb = reg[..., :3].astype("int32")
        ring = (r_eye > 1.1) & (r_lens < 0.8) & (rgb[..., 0] > 150) & (rgb[..., 0] - rgb[..., 2] > 30) & (reg[..., 3] > 200)
        skin = tuple(int(v) for v in np.median(rgb[ring], axis=0)) if ring.sum() > 10 else _skin(t, (x0, y0, x1, y1))
        patch = Image.new("RGBA", (bw, bh), skin + (255,))
        patch.putalpha(Image.fromarray(m.clip(0, 255).astype("uint8")))
        lash = Image.new("RGBA", (bw * SS, bh * SS), (0, 0, 0, 0))
        pts = [(x * SS, curve(x) * SS) for x in np.linspace(ex0 + w * 0.05, ex1 - w * 0.05, 24)]
        lw = max(2, round(w * 0.075)) * SS
        dl = ImageDraw.Draw(lash)
        dl.line(pts, fill=LASH + (255,), width=lw, joint="curve")
        for px, py in (pts[0], pts[-1]):                          # round ends
            dl.ellipse((px - lw / 2, py - lw / 2, px + lw / 2, py + lw / 2), fill=LASH + (255,))
        lash = lash.resize((bw, bh), Image.LANCZOS)
        lash.putalpha(Image.fromarray(np.minimum(np.asarray(lash.getchannel("A")), lens_m).astype("uint8")))
        patch.alpha_composite(lash)
        lay.alpha_composite(patch, (bx0, by0))
    return lay


def blink_track(n: int, fps: int = 30, seed: int = 0, gap=(2.5, 5.0), double: float = 0.15) -> list[float]:
    """Closedness per frame (0 open .. 1 shut) for n frames: blinks at random gaps, sometimes two in a row."""
    rnd = random.Random(seed)
    out = [0.0] * n
    f = int(fps * rnd.uniform(0.8, gap[1]))
    while f < n:
        for k, c in enumerate(SHAPE):
            if f + k < n:
                out[f + k] = c
        if rnd.random() < double and f + 10 < n:
            for k, c in enumerate(SHAPE):
                out[f + 6 + k] = c
        f += int(fps * rnd.uniform(*gap))
    return out
