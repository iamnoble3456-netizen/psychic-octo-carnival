"""Per-character talking rig: pose picture + mouth shape -> one frame of the character.

prof:  his own drawn mouth chart, aligned on the moustache (production/teacher2.py, unchanged, so old videos rebuild identically).
marie: mouths drawn by code in her sheet's simple style (thin dark-red line, dark mouth, white teeth, pink tongue). Her supplied
       mouth chart is a realistic, wrinkled style that does not match her cartoon face, so it is kept only as a reference.
       Her mouth is found in every pose by matching the idle pose's mouth (teacher2.match_moustache works on any face part).
Rig data per character: assets/rig/<char>/rig.json (pose -> mouth box, tilt, match score).
"""
import json
import math
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from production import teacher2
from production.assets import catalog

VISEMES = teacher2.VISEMES
# idle-pose mouth of each drawn-mouth character, read once by eye from a 4x crop of assets/rig/<char>/idle.png (2026-12-07)
SEED = {"marie": {"box": (172, 248, 258, 284), "corners": ((174, 265), (254, 255))}}
MIN_MATCH = 0.45                     # below this the pose's mouth is hidden or turned away: it stays as drawn (no lip-sync)
MOUTH_BAND = 0.07                    # the mouth's height in the picture (share of the figure height) may differ this much from idle's;
                                     # further off, the match landed on the coat or the hair (giggle, run_4): no lip-sync for that pose
HIDDEN_MOUTH = {"marie": {"yawn",      # her mouth is behind her hand: the match lands on her cheek or ear, so no lip-sync
                          "adjust_glasses"}}   # her hand covers the right corner of her mouth: a drawn mouth would cover the thumb
# poses whose mouth is DRAWN as part of the expression (shocked O, big laugh, sip, fingers at the lips): pasting a talking mouth
# over it looks wrong close up, so they stay as drawn and are shown while she reacts, not while she talks (checked 2026-12-07)
DRAWN_MOUTH = {"marie": {"shock", "giggle", "giggle_run", "run_3", "run_4", "mug_sip", "jump_1", "jump_2", "dance_1", "eureka"}}
# a calm mouth the template match misses because her head is turned: (box, left corner, right corner), read by eye from a 3x
# gridded crop of assets/rig/<char>/<pose>.png (2026-12-07)
MANUAL = {"marie": {"shopping": ((142, 244, 228, 280), (144, 250), (226, 248))}}
LINE = (150, 58, 55)                 # her lip line
INSIDE = (96, 34, 40)
TONGUE = (226, 118, 118)
TEETH = (250, 248, 244)
LIP = (214, 110, 104)
SS = 4                               # supersampling for smooth mouth edges


def rig_path(char: str):
    return catalog.RIG / char / "rig.json"


# ---------------------------------------------------------------- prof: new poses (assets/rig/prof) get his own mouth chart
# His old poses (assets/teacher2) keep teacher2.compose untouched; the new 4K-sheet poses find his moustache by template match from the
# teacher2 idle sprite and get the same 9 drawn mouths (teacher2's mouth_<v>.png), placed exactly as teacher2.mouth_patch does.
PROF_MIN_MATCH = 0.33                # every pose was looked at large (2026-12-07): the score is low on open-mouth expressions even when
                                     # the place is right, so the lists below, not the score, decide
PROF_SCALES = (0.8, 0.85, 0.9, 0.95, 1.0)
# mouth covered by a hand / prop: a pasted mouth would erase the finger, the glass or the cup
PROF_HIDDEN = {"facepalm", "mug_sip", "drink_sip", "drink_raise", "clip_read", "sit_think", "adjust_glasses"}
# mouth drawn as part of the expression (shout, laugh, sneeze, yawn, tongue out, jump yell): shown while he reacts, never while talking
PROF_DRAWN = {"shock", "sneeze", "laugh", "yawn", "mug_hot", "jump_2"}
# head turned or tilted: the front-view mouth leaves his own moustache tip showing beside it (a double moustache)
PROF_TURNED = {"think", "point_up", "bow_2", "stumble_2", "listen", "clip_tick", "wave_big", "hand_heart", "salute", "sad",
               "stumble_5", "explain2",
               "board_point", "board_present"}   # P20 (2026-12-19): the front mouth swaps his turned moustache for a front one
PROF_MANUAL = {}                     # pose -> moustache box (x0, y0, x1, y1) read by eye when the match misses


def build_prof(log=print) -> dict:
    """Moustache box per new prof pose -> assets/rig/prof/rig.json."""
    seed = np.array(Image.open(teacher2.OUT / f"{teacher2.SEED[0]}.png").convert("RGBA"))
    out = {"char": "prof", "seed": {"pose": "teacher2/" + teacher2.SEED[0], "box": list(teacher2.SEED[1])}, "poses": {}}
    for iid, it in catalog.items("prof").items():
        if it["kind"] != "still":
            continue
        p = catalog.path("prof", iid)
        if p is None or p.parent != catalog.RIG / "prof":
            continue
        t = np.array(Image.open(p).convert("RGBA"))
        if iid in PROF_MANUAL:
            box, score, why = PROF_MANUAL[iid], 1.0, None
        else:
            box, score = teacher2.match_moustache(t, seed, teacher2.SEED[1], scales=PROF_SCALES)
            why = ("hidden" if iid in PROF_HIDDEN else "drawn" if iid in PROF_DRAWN else "turned" if iid in PROF_TURNED
                   else None if box is not None and score >= PROF_MIN_MATCH else "not found")
        ok = why is None
        out["poses"][iid] = {"moustache": list(box) if ok else None, "match": round(float(score), 3),
                             **({"manual": True} if iid in PROF_MANUAL else {}), **({"no_lipsync": why} if not ok else {})}
        log(f"  prof/{iid}: moustache {box if ok else '-'} ({score:.2f}{', ' + why if why else ''})")
    rig_path("prof").write_text(json.dumps(out, indent=1), encoding="utf-8")
    rig.cache_clear()
    _prof_patch.cache_clear()
    return out


@lru_cache(maxsize=512)
def _prof_patch(box: tuple, v: str):
    """(patch, x, y): teacher2's mouth tile v scaled to the moustache `box` (the same placement as teacher2.mouth_patch)."""
    mr = teacher2.rig()["mouths"][v]
    if not mr.get("moustache"):
        return None
    px0, py0, px1, py1 = box
    mx0, my0, mx1, my1 = mr["moustache"]
    k = (px1 - px0) / (mx1 - mx0)
    m = Image.open(teacher2.OUT / f"mouth_{v}.png").convert("RGBA")
    m = m.resize((max(1, round(m.width * k)), max(1, round(m.height * k))), Image.LANCZOS)
    mw = px1 - px0
    cut = round(my1 * k)
    al = np.asarray(m.getchannel("A"))
    col = al[:, int((mx0 + mx1) / 2 * k)]
    below = np.where(col[cut:] > 128)[0]
    tile_gap = (below[-1] + 1) if len(below) else 0.3 * mw
    ky = (teacher2.CHIN_GAP * mw) / max(1.0, tile_gap)
    if 0.3 < ky < 1.2 and m.height > cut:
        bot = m.crop((0, cut, m.width, m.height))
        bot = bot.resize((m.width, max(1, round(bot.height * ky))), Image.LANCZOS)
        m2 = Image.new("RGBA", (m.width, cut + bot.height), (0, 0, 0, 0))
        m2.paste(m.crop((0, 0, m.width, cut)), (0, 0))
        m2.paste(bot, (0, cut))
        m = m2
    ox, oy = round(px0 - mx0 * k), round(py0 - my0 * k)
    ex0, ex1 = px0 - 0.02 * mw, px1 + 0.02 * mw
    ey0, ey1 = py0 - 0.05 * mw, py1 + (teacher2.CHIN_GAP + 0.12) * mw
    mask = Image.new("L", m.size, 0)
    ImageDraw.Draw(mask).ellipse([ex0 - ox, ey0 - oy, ex1 - ox, ey1 - oy], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(max(1.0, mw * 0.03)))
    m.putalpha(Image.fromarray(np.minimum(np.asarray(m.getchannel("A")), np.asarray(mask)).astype("uint8")))
    return m, ox, oy


def _compose_prof_new(pose: str, v: str) -> Image.Image:
    base = Image.open(catalog.RIG / "prof" / f"{pose}.png").convert("RGBA")
    ent = rig("prof")["poses"].get(pose)
    if v == "rest" or not ent or not ent.get("moustache"):
        return base
    p = _prof_patch(tuple(ent["moustache"]), v)
    if not p:
        return base
    m, x, y = p
    out = base.copy()
    out.paste(m, (x, y), m) if x < 0 or y < 0 else out.alpha_composite(m, (x, y))
    return out


def build(char: str, log=print) -> dict:
    """Find the mouth in every baked still of a drawn-mouth character and write assets/rig/<char>/rig.json."""
    if char == "prof":
        return build_prof(log)
    seed = SEED[char]
    idle = np.array(Image.open(catalog.path(char, "idle")).convert("RGBA"))
    (cx0, cy0), (cx1, cy1) = seed["corners"]
    tilt = math.degrees(math.atan2(cy1 - cy0, cx1 - cx0))
    out = {"char": char, "seed": {"box": list(seed["box"]), "tilt": round(tilt, 2)}, "poses": {}}
    for iid, it in catalog.items(char).items():
        if it["kind"] != "still":
            continue
        p = catalog.path(char, iid)
        if p is None or p.parent != catalog.RIG / char:
            continue
        t = np.array(Image.open(p).convert("RGBA"))
        if iid in MANUAL.get(char, {}):
            box, (ax, ay), (bx, by) = MANUAL[char][iid]
            out["poses"][iid] = {"mouth": list(box), "match": 1.0, "tilt": round(math.degrees(math.atan2(by - ay, bx - ax)), 2),
                                 "manual": True}
            log(f"  {char}/{iid}: mouth {box} (placed by hand)")
            continue
        box, score = (seed["box"], 1.0) if iid == "idle" else teacher2.match_moustache(t, idle, seed["box"])
        why = ("hidden" if iid in HIDDEN_MOUTH.get(char, ()) else "drawn" if iid in DRAWN_MOUTH.get(char, ()) else None)
        ok = box is not None and score >= MIN_MATCH and on_face(box, t, seed["box"], idle) and why is None
        out["poses"][iid] = {"mouth": list(box) if ok else None, "match": round(float(score), 3), "tilt": round(tilt, 2),
                             **({"no_lipsync": why or "not found"} if not ok else {})}
        log(f"  {char}/{iid}: mouth {box if ok else '-'} ({score:.2f}{', ' + (why or 'not found') if not ok else ''})")
    rig_path(char).write_text(json.dumps(out, indent=1), encoding="utf-8")
    rig.cache_clear()
    return out


def _rows(t: np.ndarray) -> tuple[int, int]:
    rows = np.flatnonzero(t[..., 3].max(axis=1) > 32)
    return (rows[0], rows[-1]) if len(rows) else (0, t.shape[0] - 1)


def _rel_y(box, t: np.ndarray) -> float:
    """Mouth centre height as a share of the figure (top of the hair = 0, soles = 1)."""
    top, bot = _rows(t)
    return ((box[1] + box[3]) / 2 - top) / max(1, bot - top)


def _up_from_soles(box, t: np.ndarray, height: int) -> float:
    """Mouth centre height up from the soles, as a share of her standing height (every still is stored at one scale)."""
    return (_rows(t)[1] - (box[1] + box[3]) / 2) / max(1, height)


def on_face(box, t: np.ndarray, seed_box, idle: np.ndarray) -> bool:
    """The match is on her face if its height fits idle's, measured down from the top OR up from the soles: a prop held up (the
    umbrella, M14) moves the top but not the soles; a jump (run_2) moves the soles but not the top."""
    top, bot = _rows(idle)
    return (abs(_rel_y(box, t) - _rel_y(seed_box, idle)) <= MOUTH_BAND
            or abs(_up_from_soles(box, t, bot - top) - _up_from_soles(seed_box, idle, bot - top)) <= MOUTH_BAND)



@lru_cache(maxsize=4)
def rig(char: str) -> dict:
    f = rig_path(char)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else build(char, log=lambda *a: None)


# ---------------------------------------------------------------- drawn mouths

# viseme -> (width, open height, roundness 0..1, top teeth, bottom teeth, tongue) as fractions of the rest-mouth width
SHAPES = {
    "mbp": (0.78, 0.00, 0.0, 0, 0, 0),
    "a":   (0.80, 0.46, 0.35, 1, 0, 1),
    "e":   (0.86, 0.28, 0.15, 1, 0, 1),
    "ee":  (0.92, 0.18, 0.05, 1, 1, 0),
    "o":   (0.52, 0.44, 1.00, 0, 0, 1),
    "u":   (0.38, 0.28, 1.00, 0, 0, 0),
    "fv":  (0.74, 0.17, 0.10, 1, 0, 0),    # Rhubarb G (F, V): upper teeth resting on the lower lip, so the teeth fill most of the gap
    "l":   (0.80, 0.32, 0.30, 1, 0, 2),
}
TOP_TEETH = {"fv": 0.78}               # share of the opening the upper teeth fill (default 0.32, or 0.5 with lower teeth)


def _outline(w: float, h: float, rnd: float, n: int = 48) -> list[tuple[float, float]]:
    """Closed mouth opening: a smile-shaped lens (flat top, round bottom) blending to an ellipse as roundness -> 1."""
    pts = []
    for k in range(n):
        a = 2 * math.pi * k / n
        x, y = math.cos(a) * w / 2, math.sin(a) * h / 2
        if y < 0:                                         # upper lip: flatter, rising toward the corners (a smile)
            y *= (0.45 + 0.55 * rnd)
        y -= (1 - rnd) * 0.10 * w * (abs(x) / (w / 2)) ** 2
        pts.append((x, y))
    return pts


def draw(v: str, w: float) -> Image.Image:
    """One mouth shape, centred, about w px wide (RGBA, transparent around it)."""
    W = int(w * 1.4) * SS
    H = int(w * 0.9) * SS
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy = W / 2, H / 2
    mw, mh, rnd, top, bot, tongue = SHAPES[v]
    lw = max(2, round(w * 0.045 * SS))
    if mh == 0:                                           # closed, pressed lips: one firm line with the smile's curve
        pts = [(cx + x * SS, cy + (-(0.08 * w) * (abs(x) / (mw * w / 2)) ** 2 + 0.03 * w) * SS)
               for x in np.linspace(-mw * w / 2, mw * w / 2, 24)]
        d.line(pts, fill=LINE + (255,), width=lw + SS, joint="curve")
    else:
        poly = [(cx + x * SS, cy + y * SS) for x, y in _outline(mw * w, mh * w, rnd)]
        d.polygon(poly, fill=INSIDE + (255,))
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).polygon(poly, fill=255)
        inner = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        di = ImageDraw.Draw(inner)
        ys = [p[1] for p in poly]
        y0, y1 = min(ys), max(ys)
        if top:
            di.rectangle((0, y0 - SS, W, y0 + (y1 - y0) * TOP_TEETH.get(v, 0.32 if not bot else 0.5)), fill=TEETH + (255,))
        if bot:
            di.rectangle((0, y1 - (y1 - y0) * 0.3, W, y1 + SS), fill=TEETH + (255,))
        if tongue == 1:
            di.ellipse((cx - mw * w * 0.3 * SS, y1 - (y1 - y0) * 0.45, cx + mw * w * 0.3 * SS, y1 + (y1 - y0) * 0.4), fill=TONGUE + (255,))
        elif tongue == 2:                                  # 'l': tongue tip up behind the top teeth
            di.ellipse((cx - mw * w * 0.16 * SS, y0 + (y1 - y0) * 0.2, cx + mw * w * 0.16 * SS, y0 + (y1 - y0) * 0.75), fill=TONGUE + (255,))
        im.paste(inner, (0, 0), Image.composite(inner, Image.new("RGBA", (W, H)), mask).split()[3])
        d = ImageDraw.Draw(im)
        d.line(poly + [poly[0]], fill=LINE + (255,), width=lw, joint="curve")
        # a soft lower-lip tint under the opening, as on her drawn smile
        lip = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(lip).ellipse((cx - mw * w * 0.24 * SS, y1 - 0.03 * w * SS, cx + mw * w * 0.24 * SS, y1 + 0.07 * w * SS), fill=LIP + (60,))
        im = Image.alpha_composite(lip.filter(ImageFilter.GaussianBlur(SS * 1.5)), im)
    return im.resize((W // SS, H // SS), Image.LANCZOS)


def _skin(t: np.ndarray, box) -> tuple[int, int, int]:
    """Median skin colour in a ring around the mouth box (opaque, light, not lip-red, not ink)."""
    x0, y0, x1, y1 = box
    pad = int((x1 - x0) * 0.35)
    reg = t[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad].reshape(-1, 4).astype(int)
    r, g, b, a = reg.T
    ok = (a > 240) & (r > 200) & (g > 150) & (r - g < 70) & (g > b)
    return tuple(int(v) for v in np.median(reg[ok][:, :3], axis=0)) if ok.sum() > 20 else (250, 200, 168)


def compose(char: str, pose: str, v: str = "rest") -> Image.Image:
    """The pose with mouth shape v (rest = the drawing as it is)."""
    if char == "prof":
        if (teacher2.OUT / f"{pose}.png").exists():          # his old poses: exactly as before (old videos rebuild identically)
            return teacher2.compose(pose, v)
        return _compose_prof_new(pose, v)
    _, p = catalog.resolve(char, pose)
    base = Image.open(p).convert("RGBA")
    ent = rig(char)["poses"].get(pose)
    if v == "rest" or not ent or not ent["mouth"]:
        return base
    t = np.array(base)
    x0, y0, x1, y1 = ent["mouth"]
    w = x1 - x0
    # cover the drawn smile with skin (feathered), then draw the new shape on top
    skin = Image.new("RGBA", base.size, _skin(t, ent["mouth"]) + (255,))
    m = Image.new("L", base.size, 0)
    ImageDraw.Draw(m).ellipse((x0 - w * 0.14, y0 - (y1 - y0) * 0.05, x1 + w * 0.14, y1 + (y1 - y0) * 0.3), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(max(1.5, w * 0.04)))
    m = Image.fromarray(np.minimum(np.asarray(m), t[..., 3]).astype("uint8"))
    out = Image.composite(skin, base, m)
    mouth = draw(v, w).rotate(-ent["tilt"], resample=Image.BICUBIC, expand=False)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    out.alpha_composite(mouth, (round(cx - mouth.width / 2), round(cy - mouth.height / 2)))
    return out


def contact(char: str, pose: str = "idle", scale: int = 3) -> Image.Image:
    """All visemes on one pose, face crop enlarged: for checking the mouths by eye."""
    ent = rig(char)["poses"][pose]
    x0, y0, x1, y1 = ent.get("mouth") or ent["moustache"]
    w = x1 - x0
    box = (int(x0 - w * 0.9), int(y0 - w * 1.3), int(x1 + w * 0.9), int(y1 + w * 0.6))
    tiles = []
    for v in ["rest"] + [x for x in VISEMES if x != "rest"]:
        im = compose(char, pose, v)
        bg = Image.new("RGBA", im.size, (225, 225, 225, 255))
        bg.alpha_composite(im)
        c = bg.crop(box)
        tiles.append((v, c.resize((c.width * scale, c.height * scale), Image.LANCZOS)))
    W = sum(t.width for _, t in tiles)
    can = Image.new("RGB", (W, tiles[0][1].height + 24), (40, 40, 40))
    x = 0
    for v, t in tiles:
        can.paste(t.convert("RGB"), (x, 24))
        ImageDraw.Draw(can).text((x + 6, 6), v, fill=(255, 255, 255))
        x += t.width
    return can
