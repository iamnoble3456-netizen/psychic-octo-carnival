"""Teacher v2: full-body rig from the human's Nano Banana sheets (assets/identity/v2/, 2026-12-06), used by the long-form builder.
- poses.jpg / poses_extra.jpg: full-body poses on green -> assets/teacher2/<pose>.png (Real-ESRGAN x3, feet on one baseline).
- mouths.jpg: the 9 viseme mouths (rest, mbp, a, e, ee, o, u, fv, l) -> pasted over each pose's lower face, aligned on the moustache.
- rig: assets/teacher2/rig.json -> per pose: size, foot x, moustache box, pointer hand (fingertip + arm angle) for the pointing poses.
The stick is drawn by code from the pointing hand to the exact item being spoken about (production/niche_a2_long.py)."""
import json
import math
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from config import settings as S
from production import identity

SRC = S.ROOT / "assets" / "identity" / "v2"
OUT = S.ROOT / "assets" / "teacher2"
SCALE = 3
# reading order of the figures in each sheet (rows top to bottom, left to right); None = not used
SHEETS = {
    "poses.jpg": ["idle", "point", "point_up", "book",
                  "shrug", "explain", "explain2", "shock", "wave", "wave2",
                  "walk1", "walk2", "walk3", "think", "think2", None],
    "poses_extra.jpg": [None, "cheer", None, None,
                        None, None, None, "laugh",
                        None, None, None, None],
}
VISEMES = ["rest", "mbp", "a", "e", "ee", "o", "u", "fv", "l"]      # mouths.jpg, 3 x 3, reading order
POINTING = ("point", "point_up")
# each sheet's standing-figure height (idle in poses.jpg, the plain standing figure in poses_extra.jpg): extras are scaled to match
REF_FIG = {"poses.jpg": 0, "poses_extra.jpg": 11}


def _blobs(alpha: np.ndarray, axis: int, min_gap: int, thr: int = 3) -> list[tuple[int, int]]:
    """Runs of rows (axis=1) or columns (axis=0) that hold figure pixels, split at gaps of >= min_gap empty lines."""
    on = (alpha > 40).sum(axis=axis) > thr
    runs, start, gap = [], None, 0
    for i, v in enumerate(on):
        if v:
            if start is None:
                start = i
            gap = 0
            end = i
        elif start is not None:
            gap += 1
            if gap >= min_gap:
                runs.append((start, end + 1)); start = None
    if start is not None:
        runs.append((start, end + 1))
    return runs


def figures(sheet: Image.Image) -> list[np.ndarray]:
    """Cut the keyed sheet into figure crops (RGBA arrays), row by row, left to right."""
    a = np.array(identity.key_green(sheet))
    out = []
    for y0, y1 in _blobs(a[..., 3], 1, 6):
        if y1 - y0 < 120:
            continue
        band = a[y0:y1]
        for x0, x1 in _blobs(band[..., 3], 0, 4):
            if x1 - x0 < 50:
                continue
            t = band[:, x0:x1]
            ys = np.where((t[..., 3] > 40).any(axis=1))[0]
            t = t[ys[0]:ys[-1] + 1]
            pad = 12
            t = np.pad(t, ((pad, pad), (pad, pad), (0, 0)))
            t = identity.clean_tile(t)
            out.append(t)
    return out


def _white(t: np.ndarray) -> np.ndarray:
    r, g, b, al = [t[..., i].astype("int32") for i in range(4)]
    return (al > 128) & (r > 175) & (g > 175) & (b > 175) & (np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b) < 40)


def moustache_box(t: np.ndarray, head_frac: float = 0.42) -> tuple[int, int, int, int] | None:
    """(x0, y0, x1, y1) of the moustache: the widest white run below the glasses in the head, found row by row.
    The hair is white too, so we take the white run that sits between skin on both sides (rows below the eyes)."""
    H, W = t.shape[:2]
    wh = _white(t)
    rgb = t[..., :3].astype("int32")
    skin = (t[..., 3] > 128) & (rgb[..., 0] > 170) & (rgb[..., 1] > 110) & (rgb[..., 1] < 200) & (rgb[..., 2] < 170) & (rgb[..., 0] - rgb[..., 2] > 40)
    top = np.where((t[..., 3] > 40).any(axis=1))[0][0]
    rows = []
    for y in range(top, top + int(H * head_frac)):
        xs = np.where(wh[y])[0]
        if len(xs) < 4:
            continue
        # contiguous runs of white
        splits = np.where(np.diff(xs) > 2)[0]
        for seg in np.split(xs, splits + 1):
            x0, x1 = seg[0], seg[-1]
            if x1 - x0 < 6:
                continue
            l, r = max(0, x0 - 6), min(W, x1 + 7)
            if skin[y, l:x0].any() and skin[y, x1 + 1:r].any():   # skin on both sides = a moustache row, not hair
                rows.append((y, x0, x1))
    if not rows:
        return None
    # the moustache is the largest vertical cluster of such rows
    rows.sort()
    clusters, cur = [], [rows[0]]
    for r in rows[1:]:
        if r[0] - cur[-1][0] <= 2:
            cur.append(r)
        else:
            clusters.append(cur); cur = [r]
    clusters.append(cur)
    best = max(clusters, key=lambda c: sum(x1 - x0 for _, x0, x1 in c))
    ys = [y for y, _, _ in best]
    return (min(x0 for _, x0, _ in best), min(ys), max(x1 for _, _, x1 in best) + 1, max(ys) + 1)


def _b64(im: Image.Image) -> str:
    import base64, io
    bg = Image.new("RGB", im.size, (0, 200, 0))
    bg.paste(im, (0, 0), im)
    b = io.BytesIO(); bg.save(b, "JPEG", quality=92)
    return base64.b64encode(b.getvalue()).decode()


def locate(t: np.ndarray, want_tip: bool, head_only: bool = True) -> dict:
    """Ask vision (Gemini first, local fallback) for the moustache box and, for pointing poses, the pointing fingertip.
    Coordinates come back on a 0-1000 grid of the image we send and are mapped to t's pixels."""
    from review import vision
    im = Image.fromarray(t, "RGBA")
    q = ('This is a cartoon character on green. Reply ONLY JSON: {"moustache": [ymin, xmin, ymax, xmax]'
         + (', "fingertip": [y, x]' if want_tip else "") +
         '} with coordinates on a 0-1000 grid of this image (0,0 = top-left). "moustache" = a tight box around his white moustache '
         "(not the hair, not the eyebrows, not the glasses)." + (' "fingertip" = the tip of the index finger of the pointing hand.' if want_tip else ""))
    v = vision.ask([_b64(im)], q)
    H, W = t.shape[:2]
    out = {"_model": v.get("_model")}
    m = v.get("moustache")
    if isinstance(m, list) and len(m) == 4:
        y0, x0, y1, x1 = [float(c) for c in m]
        out["moustache"] = [x0 * W / 1000, y0 * H / 1000, x1 * W / 1000, y1 * H / 1000]
    f = v.get("fingertip")
    if want_tip and isinstance(f, list) and len(f) == 2:
        out["tip"] = [float(f[1]) * W / 1000, float(f[0]) * H / 1000]
    return out


def refine_moustache(t: np.ndarray, box) -> tuple[int, int, int, int]:
    """Tighten a rough moustache box to the white pixels inside it (grown by 25 % first, so a loose box still covers it)."""
    x0, y0, x1, y1 = box
    gx, gy = (x1 - x0) * 0.25, (y1 - y0) * 0.25
    X0, Y0 = max(0, int(x0 - gx)), max(0, int(y0 - gy))
    X1, Y1 = min(t.shape[1], int(x1 + gx)), min(t.shape[0], int(y1 + gy))
    wh = _white(t[Y0:Y1, X0:X1])
    cols = wh.sum(axis=0) >= 2
    rows = wh.sum(axis=1) >= max(3, int(0.15 * (X1 - X0)))
    if cols.sum() < 5 or rows.sum() < 2:
        return int(x0), int(y0), int(x1), int(y1)
    xs, ys = np.where(cols)[0], np.where(rows)[0]
    return X0 + int(xs[0]), Y0 + int(ys[0]), X0 + int(xs[-1]) + 1, Y0 + int(ys[-1]) + 1


SEED = ("idle", (145, 300, 300, 348))
CHIN_GAP = (380 - 348) / 155                     # idle: chin bottom sits 0.21 moustache-widths under the moustache          # the idle sprite's moustache, read once by eye from a gridded crop (2026-12-06)


def _gray(t: np.ndarray) -> np.ndarray:
    a = t[..., 3:4].astype("float32") / 255
    rgb = t[..., :3].astype("float32") * a + np.array([40, 90, 60], "float32") * (1 - a)
    return rgb.mean(axis=2)


def match_moustache(t: np.ndarray, seed_img: np.ndarray, seed_box, scales=(0.9, 0.95, 1.0, 1.05, 1.1)) -> tuple[tuple[int, int, int, int], float]:
    """Find the seed pose's moustache in pose t by normalised cross-correlation (head region only, a few scales). -> (box, score)."""
    from numpy.lib.stride_tricks import sliding_window_view
    x0, y0, x1, y1 = seed_box
    pad = 14
    tpl_full = _gray(seed_img)[y0 - pad:y1 + pad, x0 - pad:x1 + pad]
    g = _gray(t)
    top = int(np.where((t[..., 3] > 40).any(axis=1))[0][0])
    region = g[top: top + int(t.shape[0] * 0.5)]
    ds = 2
    best = (None, -2.0)
    for sc in scales:
        tw, th = max(8, int(tpl_full.shape[1] * sc / ds)), max(8, int(tpl_full.shape[0] * sc / ds))
        tpl = np.asarray(Image.fromarray(tpl_full).resize((tw, th), Image.BILINEAR), "float32")
        reg = np.asarray(Image.fromarray(region).resize((region.shape[1] // ds, region.shape[0] // ds), Image.BILINEAR), "float32")
        if reg.shape[0] < th or reg.shape[1] < tw:
            continue
        win = sliding_window_view(reg, (th, tw))
        tz = (tpl - tpl.mean()) / (tpl.std() + 1e-6)
        wm = win.mean(axis=(2, 3), keepdims=True)
        ws = win.std(axis=(2, 3), keepdims=True) + 1e-6
        ncc = (((win - wm) / ws) * tz).mean(axis=(2, 3))
        iy, ix = np.unravel_index(np.argmax(ncc), ncc.shape)
        if ncc[iy, ix] > best[1]:
            bx, by = ix * ds, iy * ds + top
            w_, h_ = (x1 - x0) * sc, (y1 - y0) * sc
            best = ((int(bx + pad * sc), int(by + pad * sc), int(bx + pad * sc + w_), int(by + pad * sc + h_)), float(ncc[iy, ix]))
    return best


def tile_moustache(t: np.ndarray) -> tuple[int, int, int, int] | None:
    """Moustache box in a mouth close-up: the band of rows where white covers a big part of the width."""
    wh = _white(t)
    rows = wh.mean(axis=1) > 0.30
    if rows.sum() < 4:
        return None
    ys = np.where(rows)[0]
    # longest run of moustache rows
    runs = np.split(ys, np.where(np.diff(ys) > 3)[0] + 1)
    ys = max(runs, key=len)
    band = wh[ys[0]:ys[-1] + 1]
    xs = np.where(band.sum(axis=0) >= 2)[0]
    return int(xs[0]), int(ys[0]), int(xs[-1]) + 1, int(ys[-1]) + 1


def fingertip(t: np.ndarray, pose: str) -> tuple[int, int] | None:
    """The pointing fingertip of a pose (sheet poses point to the viewer's right)."""
    al = t[..., 3] > 100
    H, W = al.shape
    ys, xs = np.where(al)
    if pose == "point":
        x = xs.max()
        sel = ys[xs >= x - 1]
        return int(x), int(np.median(sel))
    if pose == "point_up":
        rgb = t[..., :3].astype("int32")
        skin = al & (rgb[..., 0] > 170) & (rgb[..., 0] - rgb[..., 2] > 40) & (rgb[..., 1] > 110)
        skin[:, : int(W * 0.6)] = False
        sy, sx = np.where(skin)
        y = sy.min()
        return int(np.median(sx[sy <= y + 2])), int(y)
    return None


def build(log=print) -> dict:
    """Cut, upscale and rig every pose; returns the rig (also written to assets/teacher2/rig.json)."""
    OUT.mkdir(parents=True, exist_ok=True)
    rig = {"scale": SCALE, "poses": {}}
    base_h, seed_img = None, None
    for name, order in SHEETS.items():
        figs = figures(Image.open(SRC / name))
        if len(figs) != len(order):
            raise RuntimeError(f"{name}: found {len(figs)} figures, expected {len(order)}")
        if base_h is None:
            base_h = figs[REF_FIG[name]].shape[0]
        k = base_h / figs[REF_FIG[name]].shape[0]
        if abs(k - 1) > 0.01:
            figs = [identity._premul_resize(f, (round(f.shape[1] * k), round(f.shape[0] * k))) for f in figs]
        for pose, t in zip(order, figs):
            if not pose:
                continue
            f = OUT / f"{pose}.png"
            if f.exists():                                          # upscaling is the slow part: reuse a finished sprite
                hi = np.array(Image.open(f).convert("RGBA"))
            else:
                hi = identity.upscale(t)
                Image.fromarray(hi, "RGBA").save(f)
            al = hi[..., 3] > 100
            ys, xs = np.where(al)
            foot_y = int(ys.max())
            feet = xs[ys >= foot_y - 40 * SCALE // 3]
            if pose == SEED[0]:
                seed_img = hi
            mb, score = match_moustache(hi, seed_img, SEED[1]) if pose != SEED[0] else (SEED[1], 1.0)
            ent = {"size": [hi.shape[1], hi.shape[0]], "foot": [int((feet.min() + feet.max()) / 2), foot_y],
                   "moustache": list(mb) if mb and score > 0.35 else None, "match": round(score, 3)}
            ft = fingertip(hi, pose) if pose in POINTING else None
            if ft:
                ent["tip"] = [round(ft[0]), round(ft[1])]
            rig["poses"][pose] = ent
            log(f"  {pose}: {hi.shape[1]}x{hi.shape[0]} moustache {mb} tip {ft}")
    mouths = build_mouths()
    rig["mouths"] = mouths
    (OUT / "rig.json").write_text(json.dumps(rig, indent=1), encoding="utf-8")
    return rig


def build_mouths() -> dict:
    """Cut the 3x3 viseme sheet (labels dropped), key, upscale x2, save assets/teacher2/mouth_<v>.png; returns each moustache box."""
    sheet = Image.open(SRC / "mouths.jpg").convert("RGB")
    W, H = sheet.size
    cw, ch = W / 3, H / 3
    res = {}
    for i, v in enumerate(VISEMES):
        c, r = i % 3, i // 3
        crop = sheet.crop((round(c * cw) + 4, round(r * ch) + 4, round((c + 1) * cw) - 4, round(r * ch + ch * 0.80)))
        t = np.array(identity.key_green(crop))
        t = identity.clean_tile(t)
        mb = tile_moustache(t)
        Image.fromarray(t, "RGBA").save(OUT / f"mouth_{v}.png")
        res[v] = {"size": [t.shape[1], t.shape[0]], "moustache": list(mb) if mb else None}
    return res


# ---------------------------------------------------------------- runtime

@lru_cache(maxsize=1)
def rig() -> dict:
    f = OUT / "rig.json"
    if not f.exists():
        build()
    return json.loads(f.read_text(encoding="utf-8"))


OUTLINE = (46, 33, 28)                          # the sheets' dark ink line
EDGE_INK = (1.0, 0.9, 0.55)
HOLE_MAX = 400                                  # px; enclosed transparent specks up to this size are keying noise                     # how much of the outer 1st / 2nd / 3rd pixel ring becomes ink


def _fill_specks(solid: Image.Image, max_area: int = HOLE_MAX) -> Image.Image:
    """Fill enclosed transparent specks smaller than max_area (real gaps, e.g. between an arm and the body, stay open)."""
    m = solid.copy()
    outside = m.point(lambda v: 0 if v else 255)
    ImageDraw.floodfill(outside, (0, 0), 128)
    hole = np.asarray(outside) == 255                              # transparent but not reachable from the outside
    if not hole.any():
        return m
    lab = Image.fromarray(np.where(hole, 255, 0).astype("uint8"))
    out = np.asarray(m).copy()
    ys, xs = np.nonzero(hole)
    for y, x in zip(ys, xs):
        if lab.getpixel((int(x), int(y))) != 255:
            continue
        ImageDraw.floodfill(lab, (int(x), int(y)), 100)
        comp = np.asarray(lab) == 100
        if comp.sum() <= max_area:
            out[comp] = 255
        lab.paste(Image.fromarray(np.where(comp, 0, np.asarray(lab)).astype("uint8")))
    return Image.fromarray(out)


def polish(im: Image.Image, blur: float = 1.1) -> Image.Image:
    """Clean cut-out edge (the human, 2026-12-06: "the cutting ... needs to be good and complete polished"). Keying the green sheets
    turned the anti-aliased dark outline into a 2-3 px light-tan fringe with stair steps. Re-ink the outer rings with the sheet's own
    line colour (only where they are lighter than ink, so the drawing's inner lines stay) and round the silhouette into a smooth,
    anti-aliased edge."""
    a = np.array(im.convert("RGBA")).astype("float32")
    solid = _fill_specks(Image.fromarray(((a[..., 3] > 110) * 255).astype("uint8")))
    holes = (np.asarray(solid) > 0) & (a[..., 3] <= 110)
    a[..., 3] = np.where(holes, 255, a[..., 3])                    # a keyed speck inside the hair is filled, not inked
    rings = [np.asarray(solid.filter(ImageFilter.MinFilter(n))) > 0 for n in (3, 5, 7)]
    inside = np.asarray(solid) > 0
    rgb = a[..., :3]
    lum = rgb @ np.array([0.299, 0.587, 0.114], "float32")
    ink = np.array(OUTLINE, "float32")
    prev = inside
    for r, w in zip(rings, EDGE_INK):
        band = prev & ~r & (lum > 75)
        rgb[band] = rgb[band] * (1 - w) + ink * w
        prev = r
    soft = solid.filter(ImageFilter.GaussianBlur(blur))          # 1.1 for 3x sheet art; bigger for art enlarged more (rounds its stair steps)
    alpha = np.clip((np.asarray(soft).astype("float32") - 128) * 2.2 + 128, 0, 255)
    a[..., 3] = np.minimum(alpha, np.where(inside, 255, alpha))
    return Image.fromarray(np.dstack([rgb, a[..., 3]]).clip(0, 255).astype("uint8"), "RGBA")


@lru_cache(maxsize=32)
def _pose_img(pose: str) -> Image.Image:
    """Pose sprite with a polished edge (cached: callers that draw on it take a .copy())."""
    return polish(Image.open(OUT / f"{pose}.png"))


@lru_cache(maxsize=16)
def _mouth_img(v: str) -> Image.Image:
    return Image.open(OUT / f"mouth_{v}.png").convert("RGBA")


def poses() -> list[str]:
    return list(rig()["poses"])


@lru_cache(maxsize=256)
def mouth_patch(pose: str, v: str) -> tuple[Image.Image, int, int] | None:
    """(patch RGBA, x, y) in the pose's hi-res pixel space: the viseme's lower face scaled so its moustache matches the pose's moustache,
    masked to a soft ellipse around moustache + mouth + upper chin. None when the pose has no visible moustache (back view)."""
    pr = rig()["poses"][pose]
    mr = rig()["mouths"][v]
    if not pr.get("moustache") or not mr.get("moustache"):
        return None
    px0, py0, px1, py1 = pr["moustache"]
    mx0, my0, mx1, my1 = mr["moustache"]
    k = (px1 - px0) / (mx1 - mx0)
    m = _mouth_img(v)
    m = m.resize((max(1, round(m.width * k)), max(1, round(m.height * k))), Image.LANCZOS)
    mw = px1 - px0
    # the close-ups have longer chins than the body poses: squash everything under the moustache so the chins meet
    cut = round(my1 * k)
    al = np.asarray(m.getchannel("A"))
    col = al[:, int((mx0 + mx1) / 2 * k)]
    below = np.where(col[cut:] > 128)[0]
    tile_gap = (below[-1] + 1) if len(below) else 0.3 * mw
    ky = (CHIN_GAP * mw) / max(1.0, tile_gap)
    if 0.3 < ky < 1.2 and m.height > cut:
        bot = m.crop((0, cut, m.width, m.height))
        bot = bot.resize((m.width, max(1, round(bot.height * ky))), Image.LANCZOS)
        m2 = Image.new("RGBA", (m.width, cut + bot.height), (0, 0, 0, 0))
        m2.paste(m.crop((0, 0, m.width, cut)), (0, 0))
        m2.paste(bot, (0, cut))
        m = m2
    ox = round(px0 - mx0 * k)
    oy = round(py0 - my0 * k)
    # ellipse: a little wider than the moustache, from just above it to below the chin (the tile's own alpha draws the chin)
    ex0, ex1 = px0 - 0.02 * mw, px1 + 0.02 * mw
    ey0, ey1 = py0 - 0.05 * mw, py1 + (CHIN_GAP + 0.12) * mw
    mask = Image.new("L", m.size, 0)
    d = ImageDraw.Draw(mask)
    d.ellipse([ex0 - ox, ey0 - oy, ex1 - ox, ey1 - oy], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(max(1.0, mw * 0.03)))
    a = np.minimum(np.asarray(m.getchannel("A")), np.asarray(mask))
    m.putalpha(Image.fromarray(a.astype("uint8")))
    return m, ox, oy


def compose(pose: str, v: str = "rest") -> Image.Image:
    """The pose at hi-res with mouth `v` pasted in."""
    im = _pose_img(pose).copy()
    p = mouth_patch(pose, v)
    if p:
        m, x, y = p
        im.alpha_composite(m, (x, y)) if x >= 0 and y >= 0 else im.paste(m, (x, y), m)
    return im


def contact(out) -> None:
    """Every pose with mouth 'a' plus every viseme on the idle pose's face: the human checks this sheet."""
    ps = poses()
    th = 420
    row1 = [compose(p, "a") for p in ps]
    row1 = [i.resize((round(i.width * th / i.height), th), Image.LANCZOS) for i in row1]
    fr = rig()["poses"]["idle"]["moustache"]
    mw = fr[2] - fr[0]
    box = (int(fr[0] - mw * 0.9), int(fr[1] - mw * 1.3), int(fr[2] + mw * 0.9), int(fr[3] + mw * 1.0))
    row2 = [compose("idle", v).crop(box).resize((300, round(300 * (box[3] - box[1]) / (box[2] - box[0])))) for v in VISEMES]
    W = max(sum(i.width for i in row1), sum(i.width for i in row2)) + 40
    sheet = Image.new("RGB", (W, th + row2[0].height + 60), (30, 52, 42))
    x = 10
    for i in row1:
        sheet.paste(i, (x, 10), i); x += i.width
    x = 10
    d = ImageDraw.Draw(sheet)
    for v, i in zip(VISEMES, row2):
        sheet.paste(i, (x, th + 40), i); d.text((x + 5, th + 22), v, fill="white"); x += i.width + 4
    sheet.save(out, quality=88)


if __name__ == "__main__":
    build()
