"""Channel identity art: cuts the provided teacher sheet, classroom board and bell into game-ready PNGs (assets/*), idempotent.
Sources live in assets/identity/ (teacher_sheet.webp, classroom_bg.png, bell.png). Run `python -m production.identity` after replacing a source."""
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from config import settings as S

SRC = S.ROOT / "assets" / "identity"
OUT = S.ROOT / "assets"
GRID = (4, 3)                                  # sheet layout: 4 columns x 3 rows
# row-major tiles of the sheet: (pose, mouth)
TILES = [("idle", "closed"), ("idle", "open"), ("point", "closed"), ("point", "open"),
         ("shrug", "closed"), ("shrug", "open"), ("explain", "closed"), ("explain", "open"),
         ("shock", "closed"), ("shock", "open"), ("wave", "closed"), ("wave", "open")]


def key_green(im: Image.Image, lo: float = 6.0, hi: float = 14.0) -> Image.Image:
    """Chroma-key a green background to soft alpha and remove green spill. Foreground has no green (brown/white/skin/blue)."""
    a = np.asarray(im.convert("RGB")).astype("float32")
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    d = g - np.maximum(r, b)
    alpha = 1.0 - np.clip((d - lo) / (hi - lo), 0, 1)
    g2 = np.minimum(g, np.maximum(r, b) + 4)                      # despill
    rgb = np.stack([r, g2, b], axis=-1)
    out = np.dstack([rgb, alpha * 255]).astype("uint8")
    return Image.fromarray(out, "RGBA")


SCALE = 3                                       # sprites are stored at 3x the sheet resolution (the video then only shrinks them)
MODELS = S.ROOT / "assets" / "models"
FACE = (100, 90, 215, 124)                      # glasses band (x0, y0, x1, y1): the part of the face that does not change with the mouth
MOUTH_X = (118, 206)                            # columns of the mustache + mouth patch
MOUTH_Y0 = 127                                  # just under the glasses / nose
MOUTH_MARGIN = 8                                # px kept under the lowest jaw pixel of the open mouth


def _components(alpha: np.ndarray, min_area: int = 40) -> np.ndarray:
    """Keep only 8-connected blobs of alpha > 20 with at least min_area pixels (drops slivers of the neighbouring sheet tiles)."""
    from collections import deque
    on = alpha > 20
    seen = np.zeros_like(on)
    keep = np.zeros_like(on)
    H, W = on.shape
    for y0 in range(H):
        for x0 in range(W):
            if on[y0, x0] and not seen[y0, x0]:
                q, comp = deque([(y0, x0)]), []
                seen[y0, x0] = True
                while q:
                    y, x = q.popleft(); comp.append((y, x))
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            yy, xx = y + dy, x + dx
                            if 0 <= yy < H and 0 <= xx < W and on[yy, xx] and not seen[yy, xx]:
                                seen[yy, xx] = True; q.append((yy, xx))
                if len(comp) >= min_area:
                    for y, x in comp:
                        keep[y, x] = True
    return keep


def clean_tile(t: np.ndarray) -> np.ndarray:
    """Zero the alpha of stray fragments; soften the outermost alpha edge by one pixel."""
    keep = _components(t[..., 3])
    t = t.copy()
    t[..., 3] = np.where(keep, t[..., 3], 0)
    return t


def align_open_to_closed(closed: np.ndarray, opened: np.ndarray, maxs: int = 12) -> tuple[int, int]:
    """(dy, dx) shifting the open-mouth tile onto the closed one, matched on the glasses band (identical in both drawings)."""
    x0, y0, x1, y1 = FACE
    g = lambda a: a[..., :3].astype("float32").mean(-1)
    ref = g(closed)[y0:y1, x0:x1]
    best, bs = 1e18, (0, 0)
    og = g(opened)
    for dy in range(-maxs, maxs + 1):
        for dx in range(-maxs, maxs + 1):
            m = og[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
            if m.shape != ref.shape:
                continue
            v = float(np.abs(m - ref).mean())
            if v < best:
                best, bs = v, (dy, dx)
    return bs


def mouth_box(closed: np.ndarray, opened: np.ndarray) -> tuple[int, int, int, int]:
    """(x0, y0, x1, y1) patch box on the closed tile. The bottom follows the open mouth's own cavity (dark red pixels) plus room for the lower
    lip and jaw line, and never ends above the closed chin, so an open jaw is not clipped against the closed chin line."""
    x0, x1 = MOUTH_X
    reg = opened[MOUTH_Y0:170, 128:194, :3].astype(int)
    r, g, b = reg[..., 0], reg[..., 1], reg[..., 2]
    cav = (r > g + 25) & (b > g - 15) & ((r + g + b) < 420)            # dark magenta-red mouth interior (jacket brown has g > b)
    rows = cav.sum(1)
    low = [i for i, v in enumerate(rows) if v >= 3]
    cav_bottom = MOUTH_Y0 + (max(low) if low else 20)
    ybot = cav_bottom + 14                                             # lower lip + jaw line
    return x0, MOUTH_Y0, x1, int(min(max(ybot, 156), 172))


def patch_mouth(closed: np.ndarray, opened: np.ndarray, box, feather: float = 2.5) -> np.ndarray:
    """closed tile with only the mouth box replaced from the (already aligned) open tile; soft seam."""
    x0, y0, x1, y1 = box
    m = np.zeros(closed.shape[:2], "float32")
    m[y0:y1, x0:x1] = 1.0
    m = np.asarray(Image.fromarray((m * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(feather))).astype("float32")[..., None] / 255
    out = closed.astype("float32") * (1 - m) + opened.astype("float32") * m
    return out.astype("uint8")


def despeckle(t: np.ndarray, box, max_area: int = 30, y_min: int = 465) -> np.ndarray:
    """Remove tiny dark dots on the flat white collar (rows >= y_min, below the mouth) inside `box` of an RGBA tile: generated art sometimes
    carries a stray grey pixel there. Only a dot surrounded by a uniform near-white ring is repaired, so teeth, the bow-tie pattern, lines
    and eye glints are never touched."""
    from collections import deque
    x0, y0, x1, y1 = box
    out = t.copy()
    rgb = Image.fromarray(t[..., :3])
    med = np.asarray(rgb.filter(ImageFilter.MedianFilter(9))).astype(int)
    d = np.abs(t[..., :3].astype(int) - med).max(-1)
    mask = np.zeros(d.shape, bool)
    mask[max(y0, y_min):y1, x0:x1] = (d[max(y0, y_min):y1, x0:x1] > 18) & (t[max(y0, y_min):y1, x0:x1, 3] > 200)
    seen = np.zeros_like(mask)
    H, W = mask.shape
    for ys in range(max(y0, y_min), y1):
        for xs in range(x0, x1):
            if not mask[ys, xs] or seen[ys, xs]:
                continue
            q, comp = deque([(ys, xs)]), []
            seen[ys, xs] = True
            while q and len(comp) <= max_area:
                y, x = q.popleft(); comp.append((y, x))
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        yy, xx = y + dy, x + dx
                        if 0 <= yy < H and 0 <= xx < W and mask[yy, xx] and not seen[yy, xx]:
                            seen[yy, xx] = True; q.append((yy, xx))
            if len(comp) > max_area or q:
                continue
            cy, cx = [c[0] for c in comp], [c[1] for c in comp]
            ya, yb, xa, xb = min(cy) - 4, max(cy) + 5, min(cx) - 4, max(cx) + 5
            ya, xa = max(ya, 0), max(xa, 0)
            blob = np.zeros((yb - ya, xb - xa), bool)
            for y, x in comp:
                blob[y - ya, x - xa] = True
            grow = np.asarray(Image.fromarray(blob.astype("uint8") * 255).filter(ImageFilter.MaxFilter(5))) > 0
            inner = np.asarray(Image.fromarray(blob.astype("uint8") * 255).filter(ImageFilter.MaxFilter(3))) > 0
            ring = grow & ~inner
            ring &= ~mask[ya:yb, xa:xb]
            patch = t[ya:yb, xa:xb, :3].astype(int)[ring]
            if len(patch) < 8 or patch.std(0).max() > 6 or patch.mean() < 225:
                continue                                       # not the flat white collar: leave it alone
            fill = np.median(patch, 0).astype("uint8")
            for y, x in comp:
                out[y, x, :3] = fill
    return out


def _premul_resize(t: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    a = t.astype("float32")
    al = a[..., 3:4] / 255
    pm = np.dstack([a[..., :3] * al, a[..., 3:4]])
    ims = [Image.fromarray(pm[..., i]).resize(size, Image.LANCZOS) for i in range(4)]
    r = np.stack([np.asarray(i) for i in ims], -1).astype("float32")
    alpha = np.clip(r[..., 3:4], 0, 255)
    rgb = np.where(alpha > 1, r[..., :3] / np.maximum(alpha / 255, 1e-3), 0)
    return np.dstack([np.clip(rgb, 0, 255), alpha]).astype("uint8")


def upscale(t: np.ndarray, scale: int = SCALE) -> np.ndarray:
    """Upscale an RGBA tile. Local ONNX model when one is installed under assets/models, else premultiplied Lanczos + a light sharpen."""
    try:
        from production import upscaler
        up = upscaler.upscale_rgba(t, scale)
        if up is not None:
            return up
    except Exception:
        pass
    big = _premul_resize(t, (t.shape[1] * scale, t.shape[0] * scale))
    im = Image.fromarray(big, "RGBA")
    rgb = im.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.6, percent=90, threshold=2))
    out = np.dstack([np.asarray(rgb), big[..., 3]])
    return out


def build_teacher() -> list[Path]:
    """Cut the sheet into tiles, clean them, align each open-mouth tile to its closed tile, build the open sprite as the closed one plus a
    mouth patch (everything else identical, so nothing flickers while he talks), upscale, save assets/teacher/<pose>_<closed|open>.png
    and assets/teacher/rig.json (patch boxes at native scale)."""
    import json
    sheet = key_green(Image.open(SRC / "teacher_sheet.webp"))
    W, H = sheet.size
    cw, ch = W / GRID[0], H / GRID[1]
    tiles = {}
    for i, (pose, mouth) in enumerate(TILES):
        c, r = i % GRID[0], i // GRID[0]
        t = np.array(sheet.crop((round(c * cw), round(r * ch), round(c * cw) + int(cw), round(r * ch) + int(ch))))
        m = 5                                                           # clear slivers of the neighbouring tiles at inner edges
        if r > 0: t[:m, :, 3] = 0
        if c > 0: t[:, :m, 3] = 0
        if c < GRID[0] - 1: t[:, -m:, 3] = 0
        tiles[(pose, mouth)] = clean_tile(t)
    (OUT / "teacher").mkdir(parents=True, exist_ok=True)
    paths, rig = [], {}
    for pose in dict.fromkeys(p for p, _ in TILES):
        closed, opened = tiles[(pose, "closed")], tiles[(pose, "open")]
        dy, dx = align_open_to_closed(closed, opened)
        opened = np.roll(np.roll(opened, dy, axis=0), dx, axis=1)
        box = mouth_box(closed, opened)
        hi_c, hi_o = upscale(closed), upscale(opened)                    # upscale both drawings, THEN patch: identical outside the mouth box
        hi_o = despeckle(hi_o, tuple(v * SCALE for v in box))
        patched = patch_mouth(hi_c, hi_o, tuple(v * SCALE for v in box), feather=2.5 * SCALE)
        rig[pose] = {"box": list(box), "shift": [dy, dx], "scale": SCALE}
        for m, t in (("closed", hi_c), ("open", patched)):
            p = OUT / "teacher" / f"{pose}_{m}.png"
            Image.fromarray(t, "RGBA").save(p); paths.append(p)
    (OUT / "teacher" / "rig.json").write_text(json.dumps(rig, indent=1), encoding="utf-8")
    return paths


def build_bell() -> Path:
    im = Image.open(SRC / "bell.png").convert("RGBA").crop((6, 10, 207, 345))     # drop the dark edge strips of the source
    k = key_green(im, 10, 40)
    p = OUT / "bell.png"
    k.save(p)
    return p


K = 1080 / 896                                   # classroom source -> 1080 px wide
BG_Y0 = 300                                      # where the scaled board starts (the strip above holds the brand bar on the wall)
SLOTS = {"a": (106, 551, 512, 897), "b": (568, 551, 974, 897)}   # white photo slots of the board in the 1080x1920 background
VS_CENTER = (540, 740)
BOARD = (34, 487, 1046, 1439)                    # chalkboard interior


def build_background() -> Path:
    """1080x1920 classroom: the supplied board scaled to full width, slots and VS removed (we draw photos in), wall above, desk extended below."""
    src = Image.open(SRC / "classroom_bg.png").convert("RGB")
    a = np.asarray(src).astype("float32")
    patch = a[560:900, :, :]                                   # clean board texture from lower down
    m = np.zeros(a.shape[:2], "float32"); m[184:524, 52:844] = 1.0
    m = np.asarray(Image.fromarray((m * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(7))).astype("float32")[..., None] / 255
    fill = a.copy(); fill[184:524] = patch
    a = a * (1 - m) + fill * m
    src = Image.fromarray(a.astype("uint8"))
    h = round(src.height * K)
    board = src.resize((1080, h), Image.LANCZOS)
    canvas = Image.new("RGB", (1080, 1920), tuple(np.asarray(board)[3, 3]))
    canvas.paste(board, (0, BG_Y0))
    bottom = BG_Y0 + h
    if bottom < 1920:                                           # stretch the desk strip to reach the bottom of the frame
        desk = board.crop((0, h - 110, 1080, h)).resize((1080, 110 + 1920 - bottom), Image.LANCZOS)
        canvas.paste(desk, (0, bottom - 110))
    p = OUT / "classroom_bg.png"
    canvas.save(p)
    return p


if __name__ == "__main__":
    build_teacher(); build_bell(); build_background()
