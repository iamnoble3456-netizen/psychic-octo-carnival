"""Every prof pose on one stage: the 17 teacher2 sprites (assets/teacher2) AND the 64 newer stills (assets/rig/prof), with one API.

Before 2026-12-08 the stage (production/stage.py) and the duo bits only knew the 17 teacher2 sprites, so the 64 newer stills were cut,
rigged and catalogued but never drawn (the human: "why don't I see the new poses active in the renders?"). Now:

  info(pose)   size, foot anchor, moustache box (None = this pose does not lip-sync), and why not
  img(pose)    the edge-polished sprite (teacher2.polish), cached
  mouth(pose, v)  the mouth overlay (RGBA, x, y) in the pose's pixel space, or None
  talks(pose)  can this pose lip-sync

The mouth blend (BLEND = True, style >= 2; the human: "his mouth looks like a pasted-on mask"). The old patch replaced the whole
lower face with the mouth chart's drawing: its moustache is whiter, larger and differently shaded than the pose's own, and its chin
skin is a different tone, so every word swapped his moustache and showed an oval seam. The blend instead:
  1. keeps the POSE'S OWN moustache on top, always (the chart's moustache is cut out of the patch);
  2. colour-matches the patch's skin and ink to the pose (median skin / ink around the mouth, per channel);
  3. lifts the pose's moustache a little as the jaw opens (a few px at 1080p, more on "a" / "o"), and fills the strip it uncovers
     with the patch's own upper-lip row, so the moustache moves with the mouth instead of sitting still above a moving sticker.
BLEND = False keeps the old patch exactly (style-1 videos such as dark-traits rebuild identically).
"""
from __future__ import annotations

import json
from functools import lru_cache

import numpy as np
from PIL import Image, ImageFilter

from production import teacher2 as T2
from production.assets import catalog

BLEND = False                         # set by the long-form builder for style >= 2 scripts
NEW = catalog.RIG / "prof"
# how far the jaw is open per mouth shape (0..1): drives the moustache lift
OPEN = {"rest": 0.0, "mbp": 0.0, "a": 1.0, "o": 0.9, "e": 0.6, "l": 0.6, "u": 0.45, "ee": 0.35, "fv": 0.25}
LIFT = 0.032                          # moustache-widths of lift at OPEN = 1


def is_old(pose: str) -> bool:
    return (T2.OUT / f"{pose}.png").exists()


@lru_cache(maxsize=1)
def names() -> tuple[str, ...]:
    """All drawable prof poses: teacher2's first, then every rigged still in assets/rig/prof."""
    old = list(T2.rig()["poses"])
    new = sorted(p.stem for p in NEW.glob("*.png") if (NEW / f"{p.stem}.json").exists() and p.stem not in old)
    return tuple(old + new)


def new_names() -> list[str]:
    return [p for p in names() if not is_old(p)]


@lru_cache(maxsize=256)
def info(pose: str) -> dict:
    if is_old(pose):
        return T2.rig()["poses"][pose]
    from production import rig
    meta = json.loads((NEW / f"{pose}.json").read_text(encoding="utf-8"))
    ent = rig.rig("prof")["poses"].get(pose, {})
    return {"size": meta["size"], "foot": meta["foot"], "moustache": ent.get("moustache"), "match": ent.get("match"),
            "no_lipsync": ent.get("no_lipsync") if not ent.get("moustache") else None, "new": True}


def has(pose: str) -> bool:
    return pose in names()


def talks(pose: str) -> bool:
    return bool(has(pose) and info(pose).get("moustache"))


@lru_cache(maxsize=96)
def img(pose: str) -> Image.Image:
    if is_old(pose):
        return T2._pose_img(pose)
    return T2.polish(Image.open(NEW / f"{pose}.png"))


def _raw_patch(pose: str, v: str):
    if is_old(pose):
        return T2.mouth_patch(pose, v)
    from production import rig
    box = info(pose).get("moustache")
    return rig._prof_patch(tuple(box), v) if box else None


@lru_cache(maxsize=1200)
def mouth(pose: str, v: str):
    """(overlay RGBA, x, y) in the pose's pixel space, or None (rest / pose that does not talk)."""
    if v == "rest" or not talks(pose):
        return None
    if BLEND:
        return blend(pose, v)
    return _raw_patch(pose, v)


# ---------------------------------------------------------------- the blend
def _lum(rgb: np.ndarray) -> np.ndarray:
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def _hair(rgba: np.ndarray) -> np.ndarray:
    """White / light-grey moustache hair: bright, unsaturated, opaque."""
    rgb = rgba[..., :3].astype("float32")
    mx, mn = rgb.max(-1), rgb.min(-1)
    sat = (mx - mn) / np.maximum(mx, 1)
    return (_lum(rgb) > 165) & (sat < 0.20) & (rgba[..., 3] > 200)


def _skin(rgba: np.ndarray, m: np.ndarray) -> np.ndarray:
    rgb = rgba[..., :3].astype("float32")
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    return m & (rgba[..., 3] > 220) & (r > 150) & (r > g + 12) & (g > b) & (r - b > 45) & (r - b < 150)


def _ink(rgba: np.ndarray, m: np.ndarray) -> np.ndarray:
    return m & (rgba[..., 3] > 220) & (_lum(rgba[..., :3].astype("float32")) < 85)


@lru_cache(maxsize=96)
def moustache_mask(pose: str) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """(mask over the whole pose, bbox): the pose's own moustache (largest hair blob around its box) plus its ink outline."""
    from scipy import ndimage
    base = np.asarray(img(pose))
    x0, y0, x1, y1 = info(pose)["moustache"]
    mw, mh = x1 - x0, y1 - y0
    H, W = base.shape[:2]
    rx0, rx1 = max(0, int(x0 - 0.40 * mw)), min(W, int(x1 + 0.40 * mw))
    ry0, ry1 = max(0, int(y0 - 0.30 * mh)), min(H, int(y1 + 0.60 * mh))
    hair = np.zeros((H, W), bool)
    hair[ry0:ry1, rx0:rx1] = _hair(base[ry0:ry1, rx0:rx1])
    lab, n = ndimage.label(hair)
    if n == 0:
        return np.zeros((H, W), bool), (x0, y0, x1, y1)
    sizes = ndimage.sum(hair, lab, range(1, n + 1))
    keep = lab == (1 + int(np.argmax(sizes)))
    keep = ndimage.binary_fill_holes(keep)
    has = keep.any(0)
    top = np.where(has, keep.argmax(0), H)                          # first hair row per column
    ring = max(2, round(mw * 0.022))
    keep = ndimage.binary_dilation(keep, iterations=ring)           # its own ink outline ...
    yy = np.arange(H)[:, None]
    keep &= yy >= np.minimum(top, H)[None, :] - 1                   # ... but never upward (the nose's ink stays where it is)
    keep &= base[..., 3] > 0
    ys, xs = np.nonzero(keep)
    return keep, (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)


SPIKY = {"a", "e"}                    # chart mouths drawn with dark mouth between hanging hair spikes (looked at 2026-12-08)
JAW = 0.055                           # moustache-widths the chin drops at OPEN = 1


def _fill(rgb: np.ndarray, hole: np.ndarray, iters: int = 400, ok: np.ndarray | None = None) -> np.ndarray:
    """Paint `hole` from its surroundings (harmonic fill: each pixel becomes the mean of its 4 neighbours, repeated), so the
    pose's own skin shading continues across the old smile line instead of a flat patch."""
    out = rgb.astype("float32").copy()
    if not hole.any():
        return out
    ring = ~hole
    out[hole] = np.median(out[ring & (np.roll(hole, 2, 0) | np.roll(hole, -2, 0) | np.roll(hole, 2, 1) | np.roll(hole, -2, 1))], 0) \
        if (ring & np.roll(hole, 2, 0)).any() else out[hole]
    w = (ok if ok is not None else np.ones(hole.shape, bool)).astype("float32")[..., None]   # only the face's own pixels feed the fill
    for _ in range(iters):
        num = sum(np.roll(out * w, s_, a_) for s_, a_ in ((1, 0), (-1, 0), (1, 1), (-1, 1)))
        den = sum(np.roll(w, s_, a_) for s_, a_ in ((1, 0), (-1, 0), (1, 1), (-1, 1)))
        avg = num / np.maximum(den, 1e-3)
        upd = hole & (den[..., 0] > 0.5)                            # a pixel is painted once a real neighbour reaches it
        out[upd] = avg[upd]
        w[upd] = 1.0
    return out


@lru_cache(maxsize=1)
def _rest_bottom(n: int = 200) -> np.ndarray:
    """Bottom of the chart's moustache (hair + its blue-grey outline) on the closed-mouth tile, sampled at n points across the
    moustache box, in moustache-widths below the box bottom (nan = no moustache in that column)."""
    from scipy import ndimage
    mr = T2.rig()["mouths"]["rest"]
    x0, y0, x1, y1 = mr["moustache"]
    t = np.asarray(Image.open(T2.OUT / "mouth_rest.png").convert("RGBA"))
    rgb = t[..., :3].astype("int32")
    hairy = _hair(t) | ((rgb[..., 2] > rgb[..., 0] + 10) & (t[..., 3] > 200))
    near = np.zeros_like(hairy)
    near[max(0, y0 - 5):int(y1 + 0.25 * (x1 - x0)), max(0, x0 - 5):x1 + 5] = True
    lab, nl = ndimage.label(hairy & near)
    out = np.full(n, np.nan)
    if not nl:
        return out
    big = lab == (1 + int(np.argmax(ndimage.sum(hairy, lab, range(1, nl + 1)))))
    for i in range(n):
        c = int(round(x0 + (x1 - x0) * i / (n - 1)))
        rows = np.nonzero(big[:, max(0, c - 1):c + 2].any(1))[0]
        if len(rows):
            out[i] = (rows.max() + 1 - y1) / (x1 - x0)
    return out


@lru_cache(maxsize=16)
def chart_mouth(v: str, mw_px: int):
    """The drawn mouth alone from the mouth chart (mouth_<v>.png): opening, lips, teeth, tongue and its lip line, without the chart's
    moustache, chin or skin. Scaled so the chart's moustache width = mw_px. Returns (RGBA, cx, top) with cx/top = where its centre
    and top edge are in the returned image."""
    from scipy import ndimage
    mr = T2.rig()["mouths"][v]
    mx0, my0, mx1, my1 = mr["moustache"]
    k = mw_px / (mx1 - mx0)
    t = Image.open(T2.OUT / f"mouth_{v}.png").convert("RGBA")
    t = np.asarray(t.resize((max(1, round(t.width * k)), max(1, round(t.height * k))), Image.LANCZOS))
    x0, y0, x1, y1 = (round(c * k) for c in (mx0, my0, mx1, my1))
    mw = x1 - x0
    cx = (x0 + x1) // 2
    # the chart's own moustache bottom, per column: read on the closed-mouth tile (no teeth touching it) and mapped onto this tile
    # by the moustache box; everything above it, plus its blue-grey outline, is moustache, never mouth
    hb_col = np.full(t.shape[1], -1)
    rb = _rest_bottom()
    for c in range(t.shape[1]):
        u = (c - x0) / mw
        if 0 <= u <= 1:
            r = rb[min(len(rb) - 1, int(round(u * (len(rb) - 1))))]
            if r == r:
                hb_col[c] = int(round(y1 + r * mw))
    # ... and this tile's own hair outline (blue-grey, never on teeth or lips) where it hangs lower (open mouths draw it lower)
    rgb0 = t[..., :3].astype("int32")
    outl = (rgb0[..., 2] > rgb0[..., 0] + 25) & (rgb0[..., 1] > rgb0[..., 0] + 5) & (t[..., 3] > 200)
    outl[int(y1 + 0.22 * mw):] = False
    outl[:max(0, y0)] = False
    own = np.where(outl.any(0), t.shape[0] - 1 - np.argmax(outl[::-1], 0), -1)
    hb_col = np.where((own > hb_col) & (hb_col >= 0), own, hb_col)
    hair = (np.arange(t.shape[0])[:, None] <= hb_col[None, :] + max(2, round(mw * 0.03))) & (hb_col[None, :] >= 0)
    y_lo, y_hi = int(y0 + 0.15 * (y1 - y0)), min(t.shape[0], int(y1 + 0.42 * mw))
    x_lo, x_hi = int(cx - 0.36 * mw), int(cx + 0.36 * mw)
    reg = np.zeros(t.shape[:2], bool)
    reg[y_lo:y_hi, x_lo:x_hi] = True
    sk = _skin(t, reg)
    sk = ndimage.binary_opening(sk, iterations=1)
    rgb_ = t[..., :3].astype("int32")
    yy_ = np.arange(t.shape[0])[:, None]
    teal = (rgb_[..., 2] > rgb_[..., 0] + 18) & (yy_ <= hb_col[None, :] + 0.08 * mw)   # outline of a hanging hair tip
    cand = reg & ~sk & (t[..., 3] > 160) & ~hair & ~teal
    lab, n = ndimage.label(cand)
    if n == 0:
        return None
    # the mouth = the blob(s) crossing the centre column just under the moustache
    col = lab[:, cx - 2:cx + 3]
    ids = set(np.unique(col[int(y1 - 0.25 * (y1 - y0)):int(y1 + 0.30 * mw)])) - {0}
    if not ids:
        sizes = ndimage.sum(cand, lab, range(1, n + 1))
        ids = {1 + int(np.argmax(sizes))}
    mask = np.isin(lab, list(ids))
    yy_m, xx_m = np.mgrid[0:t.shape[0], 0:t.shape[1]]
    mask &= ((xx_m - cx) / (0.31 * mw)) ** 2 + ((yy_m - (y1 + 0.15 * mw)) / (0.30 * mw)) ** 2 < 1   # the mouth, not a cheek line
    mask = ndimage.binary_fill_holes(mask)
    # smooth top edge: the chart's open mouths show dark mouth between hanging hair spikes; cut along a curve under the deepest notch
    if v in SPIKY:
        has_c = mask.any(0)
        top_c = np.where(has_c, mask.argmax(0), 0)
        k_ = max(3, int(0.10 * mw)) | 1
        top_s = ndimage.uniform_filter1d(ndimage.maximum_filter1d(top_c, k_).astype("float32"), k_)
        mask &= yy_m >= top_s[None, :]
    mask = ndimage.binary_dilation(mask, iterations=1)
    ys, xs = np.nonzero(mask)
    bx0, by0, bx1, by1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    a = ndimage.gaussian_filter(mask.astype("float32"), 0.6) * (t[..., 3] / 255.0)
    out = t.copy()
    out[..., 3] = (a * 255).clip(0, 255).astype("uint8")
    crop = out[by0:by1, bx0:bx1]
    # where the chart's moustache bottom is, relative to this crop: the mouth hangs from there
    hang = int(np.median(hb_col[cx - 3:cx + 4])) + 1 - by0
    return Image.fromarray(crop, "RGBA"), cx - bx0, int(hang)


@lru_cache(maxsize=96)
def chin(pose: str) -> int:
    """y just under the chin's ink line: the first dark ink run on the face's centre column clearly below the smile
    (> 0.2 moustache-widths under the moustache). Below it is the neck, which the dropping chin may cover."""
    base = np.asarray(img(pose)).astype("float32")
    x0, y0, x1, y1 = info(pose)["moustache"]
    mw = x1 - x0
    cx = (x0 + x1) // 2
    lum = _lum(base[:, cx - 2:cx + 3, :3].mean(1))
    y = int(y1 + 0.2 * mw)
    end = min(base.shape[0] - 2, int(y1 + 0.7 * mw))
    while y < end and lum[y] >= 95:
        y += 1
    while y < end and lum[y] < 95:
        y += 1
    return y + 1


def blend(pose: str, v: str, raw=None):
    """The mouth overlay that keeps the pose's own face. See the module docstring."""
    from scipy import ndimage
    base = np.asarray(img(pose)).astype("float32")
    H, W = base.shape[:2]
    x0, y0, x1, y1 = info(pose)["moustache"]
    mw = x1 - x0
    keep, (kx0, ky0, kx1, ky1) = moustache_mask(pose)
    o = OPEN.get(v, 0.5)
    lift = int(round(o * LIFT * mw))
    jaw = o * JAW * mw
    cx0, cx1 = max(0, int(x0 - 0.25 * mw)), min(W, int(x1 + 0.25 * mw))
    cy0, cy1 = max(0, int(ky0 - lift - 2)), min(H, int(y1 + 0.75 * mw))
    B = base[cy0:cy1, cx0:cx1].copy()
    K = keep[cy0:cy1, cx0:cx1]
    ch, cw = B.shape[:2]
    yy, xx = np.mgrid[0:ch, 0:cw]
    # the pose's moustache bottom along its centre third, and the face's chin line (lowest skin under the mouth)
    mcx = (x0 + x1) / 2 - cx0
    c0, c1 = int(mcx - mw / 6), int(mcx + mw / 6)
    bot = [np.nonzero(K[:, c])[0].max() for c in range(c0, c1) if K[:, c].any()]
    mb = int(np.median(bot)) if bot else int(y1 - cy0)
    # 1. erase the pose's drawn smile under the moustache: a soft lens of its own skin, painted from the surroundings
    hole = (((xx - mcx) / (0.30 * mw)) ** 2 + ((yy - (mb + 0.07 * mw)) / (0.13 * mw)) ** 2 < 1) & ~K & (B[..., 3] > 200)
    if lift > 0:                                                     # the strip the lifted moustache uncovers is painted too
        hole |= K & ~np.roll(K, -lift, axis=0) & (B[..., 3] > 200)
    rgb = _fill(B[..., :3], hole, ok=(B[..., 3] > 200) & ~hole & ~K)
    # 2. jaw: below the mouth line the face is stretched down by `jaw` px inside the face's width (the chin moves, the collar stays)
    if jaw >= 0.5:
        ya = mb + 0.04 * mw                                          # the stretch starts at the mouth line
        yb = chin(pose) - cy0                                        # ... and ends just under his chin line (it moves down)
        fy = yy.astype("float32")
        src = np.where(fy <= ya, fy, np.where(fy >= yb + jaw, fy, ya + (fy - ya) * (yb - ya) / (yb + jaw - ya)))
        wx = np.clip(1 - np.abs(xx - mcx) / (0.42 * mw), 0, 1) ** 0.6       # full in the middle, none at the cheeks' edge
        src = fy + (src - fy) * wx
        y0i = np.clip(np.floor(src).astype(int), 0, ch - 1); y1i = np.clip(y0i + 1, 0, ch - 1); fr = (src - y0i)[..., None]
        full = np.dstack([rgb, B[..., 3]])
        full = full[y0i, xx] * (1 - fr) + full[y1i, xx] * fr
        rgb, alpha = full[..., :3], full[..., 3]
    else:
        alpha = B[..., 3]
    out = np.dstack([rgb, alpha])
    # 3. the chart's mouth, colour-matched (its ink -> the pose's ink), hung from the moustache bottom, tucked under it a little
    cm = chart_mouth(v, int(mw))
    if cm is not None:
        mim, mcx_, hang = cm
        ma = np.asarray(mim).astype("float32")
        ramp = np.clip((np.arange(ma.shape[0]) - hang) / max(2.0, 0.03 * mw), 0, 1)   # soft top edge right under the moustache
        ma[..., 3] *= ramp[:, None]
        zone = (yy > mb) & (yy < mb + 0.5 * mw) & (np.abs(xx - mcx) < 0.45 * mw)
        bi = _ink(B.astype("uint8"), zone & ~K)
        mi = _ink(ma.astype("uint8"), np.ones(ma.shape[:2], bool))
        if bi.sum() > 10 and mi.sum() > 10:
            g = np.clip((np.median(B[..., :3][bi], 0) + 4) / (np.median(ma[..., :3][mi], 0) + 4), 0.7, 1.4)
            wl = np.clip((_lum(ma[..., :3]) - 60) / 80, 0, 1)[..., None]
            ma[..., :3] = np.clip(ma[..., :3] * (wl + (1 - wl) * g), 0, 255)
        px, py = int(round(mcx - mcx_)), int(round(mb - 0.03 * mw - hang + lift * 0.5))
        sy0, sx0 = max(0, -py), max(0, -px)
        ey, ex = min(ma.shape[0], ch - py), min(ma.shape[1], cw - px)
        if ey > sy0 and ex > sx0:
            seg = ma[sy0:ey, sx0:ex]
            a = seg[..., 3:4] / 255 * (out[py + sy0:py + ey, px + sx0:px + ex, 3:4] / 255)
            dst = out[py + sy0:py + ey, px + sx0:px + ex]
            dst[..., :3] = seg[..., :3] * a + dst[..., :3] * (1 - a)
    # 4. the pose's own moustache on top, lifted a little as the jaw opens
    mo = np.dstack([B[..., :3], np.minimum(B[..., 3], ndimage.gaussian_filter(K.astype("float32"), 0.6) * 255)])
    if lift > 0:
        mo = np.roll(mo, -lift, axis=0)
        mo[-lift:] = 0
    a = mo[..., 3:4] / 255
    out[..., :3] = mo[..., :3] * a + out[..., :3] * (1 - a)
    out[..., 3] = np.maximum(out[..., 3], mo[..., 3])
    return Image.fromarray(out.clip(0, 255).astype("uint8"), "RGBA"), cx0, cy0


def compose(pose: str, v: str = "rest") -> Image.Image:
    im = img(pose).copy()
    p = mouth(pose, v)
    if p:
        mm, x, y = p
        im.alpha_composite(mm, (x, y))
    return im


@lru_cache(maxsize=900)
def composed(pose: str, v: str, blended: bool) -> Image.Image:
    """The pose with mouth v, blended or plain, independent of the BLEND switch (Shorts always blend; 2026-12-08). Do not modify."""
    im = img(pose).copy()
    if v != "rest" and talks(pose):
        p = blend(pose, v) if blended else _raw_patch(pose, v)
        if p:
            mm, x, y = p
            im.alpha_composite(mm, (x, y))
    return im
