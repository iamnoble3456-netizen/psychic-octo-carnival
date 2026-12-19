"""The channel's teacher host. Art: the supplied character sheet, cut by production/identity.py into assets/teacher/<pose>_<closed|open>.png.
Lip-sync: `levels` + `mouth_states` turn the voice loudness into closed/half/open per video frame ("half" shows the open sprite).
Poses: idle, point (raised pointer, mirror to aim left), shrug, explain (adjusting glasses with the ruler), shock (hands on head), wave
(the sign-off pose). Open-mouth sprites are the closed sprite plus a mouth patch (identity.patch_mouth), so only the mouth changes while he talks."""
from functools import lru_cache

import numpy as np
from PIL import Image

from config import settings as S

ASSETS = S.ROOT / "assets"
POSES = ("idle", "point", "shrug", "explain", "shock", "wave")
MOUTHS = ("closed", "half", "open")


def levels(data, sr: int, n_frames: int, fps: int = 30) -> list[float]:
    """Voice loudness (RMS) around each video frame of one sentence, 0..~1 relative to the sentence's loud syllables."""
    out = []
    for i in range(n_frames):
        c = int((i / fps) * sr)
        w = data[max(0, c - int(0.02 * sr)): c + int(0.03 * sr)]
        out.append(float(np.sqrt(np.mean(w.astype("float64") ** 2))) if len(w) else 0.0)
    ref = sorted(out)[int(0.9 * (len(out) - 1))] if out else 0.0
    return [min(1.5, v / ref) if ref > 1e-6 else 0.0 for v in out]


def mouth_states(lv: list[float], open_on: float = 0.6, open_off: float = 0.4, half_on: float = 0.2, half_off: float = 0.12) -> list[str]:
    """closed/half/open per frame with hysteresis, so the mouth follows syllables without flickering."""
    st, out = "closed", []
    for v in lv:
        if st == "open":
            st = "open" if v >= open_off else ("half" if v >= half_off else "closed")
        elif st == "half":
            st = "open" if v >= open_on else ("half" if v >= half_off else "closed")
        else:
            st = "open" if v >= open_on else ("half" if v >= half_on else "closed")
        out.append(st)
    return out


def pose_for(kind: str, hint: str = "") -> tuple[str, bool]:
    """(pose, mirror) for a sentence: reactions on the hook and jokes, pointing at the photo being discussed, shrug on the question."""
    if kind in ("hook", "joke"):
        return "shock", False
    if hint == "shrug":
        return "shrug", False
    if hint in ("left", "right"):
        return ("point", hint == "left")                  # the raised arm is on the viewer's right, so mirror to aim at the left photo
    if hint in POSES:
        return hint, False
    return "idle", False


def _load(pose: str, mouth: str) -> Image.Image:
    f = ASSETS / "teacher" / f"{pose}_{mouth}.png"
    if not f.exists():                                     # fresh checkout: cut the art from assets/identity/
        from production import identity
        identity.build_teacher()
    return Image.open(f).convert("RGBA")


@lru_cache(maxsize=64)
def sprite(pose: str, mouth: str, mirror: bool, height: int) -> Image.Image:
    im = _load(pose, "closed" if mouth == "closed" else "open")
    if mirror:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    return im.resize((round(im.width * height / im.height), height), Image.LANCZOS)


def ease_out_back(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


ENTRANCE_SEC = 0.0                 # 2026-12-09 (the human): no grow-in; he is already standing there on frame 0 (was 0.45)


def motion(t: float, age: float, walk: float, lvl: float, pose: str) -> tuple[float, float]:
    """(scale, dy) of the teacher at video time t, anchored on his bottom centre.
    entrance: pops up with an overshoot in the first 0.45 s; punch: every pose change lands with a quick scale-in (bigger on shock);
    breathing: slow 1.2 % swell; hop: a small jump while he walks to the other card (walk goes 0..1); voice bob: lifts a few px on loud syllables."""
    e = ease_out_back(t / ENTRANCE_SEC) if t < ENTRANCE_SEC else 1.0
    scale = (0.35 + 0.65 * e) if t < ENTRANCE_SEC else 1.0
    dy = (1 - e) * 150 if t < ENTRANCE_SEC else 0.0
    if t >= ENTRANCE_SEC and t > 0.2:
        amp = 0.10 if pose == "shock" else 0.06
        scale *= 1 + amp * max(0.0, 1 - age / 0.18) ** 2
    scale *= 1 + 0.012 * np.sin(2 * np.pi * t / 2.6)
    if 0.0 < walk < 1.0:
        dy -= 22 * np.sin(np.pi * walk)
    dy -= 5 * min(max(lvl, 0.0), 1.2)
    return float(scale), float(dy)


@lru_cache(maxsize=48)
def _hi(pose: str, mouth: str, mirror: bool) -> Image.Image:
    im = _load(pose, "closed" if mouth == "closed" else "open")
    return im.transpose(Image.FLIP_LEFT_RIGHT) if mirror else im


@lru_cache(maxsize=256)
def sprite_with_shadow(pose: str, mouth: str, mirror: bool, height: int):
    """(sprite, shadow) at this height, resized straight from the hi-res art. The shadow is a soft dark copy used to lift him off the board."""
    from PIL import ImageFilter
    hi = _hi(pose, mouth, mirror)
    sp = hi.resize((round(hi.width * height / hi.height), height), Image.LANCZOS)
    sh = Image.new("RGBA", sp.size, (0, 0, 0, 0))
    a = sp.getchannel("A").point(lambda v: int(v * 0.38)).filter(ImageFilter.GaussianBlur(10))
    sh.putalpha(a)
    return sp, sh


def draw(im: Image.Image, pose: str, mouth: str, mirror: bool, cx: int, t: float, age: float, walk: float, lvl: float,
         base_h: int, frame_h: int) -> None:
    """Paste the teacher onto `im` (his bottom edge sits on the bottom of the frame), with entrance, punch, breathing, hop and voice bob."""
    scale, dy = motion(t, age, walk, lvl, pose)
    h = max(40, int(round(base_h * scale / 4)) * 4)            # quantised so the cache is reused between frames
    sp, sh = sprite_with_shadow(pose, mouth, mirror, h)
    x, y = cx - sp.width // 2, frame_h - sp.height + 8 + int(round(dy))
    im.paste(sh, (x + 4, y + 10), sh)
    im.paste(sp, (x, y), sp)


def prerender() -> None:
    """Load every sprite once in the parent so pool workers only read files."""
    for p in POSES:
        for m in ("closed", "open"):
            _load(p, m)
    bell_image(0.0, 100)


@lru_cache(maxsize=1)
def _bell_upright() -> Image.Image:
    f = ASSETS / "bell.png"
    if not f.exists():
        from production import identity
        identity.build_bell()
    return Image.open(f).convert("RGBA").rotate(21, resample=Image.BICUBIC, expand=True)   # the supplied bell leans; stand it up


def bell_image(angle: float, height: int) -> Image.Image:
    """The bell swinging by `angle` degrees about its handle. The returned image is square and its CENTRE is the pivot (handle top)."""
    b = _bell_upright()
    k = height / b.height
    b = b.resize((round(b.width * k), height), Image.LANCZOS)
    R = height + 10
    cv = Image.new("RGBA", (2 * R, 2 * R), (0, 0, 0, 0))
    cv.paste(b, (R - b.width // 2, R - 8), b)               # pivot = top centre of the bell, placed in the middle of the canvas
    return cv.rotate(angle, resample=Image.BICUBIC, center=(R, R))


# ---- teacher v2 in the Shorts (9 drawn mouths, blinks, nods): the long videos' full-body prof (production/teacher2.py) -------------
V2_H = 1100                         # full-figure height in the Short (sprites ~897 px, x1.23): about the old waist-up teacher's size
V2_SHOW = 0.62                      # how much of him shows above the bottom edge: his hair stays under the lowest caption line
                                    # even at the top of a punch or a hop (looked at 2026-12-07)
V2_POSE = {"point": "point_up"}     # in a Short the cards are above him: the raised arm reaches them, the level one points at the desk


SHORT_BLEND = True                  # 2026-12-08: the long videos' blended mouth in every Short (his own moustache on top, no mask look)


def _idle_ref() -> tuple[float, float, float]:
    """(width, height, foot_x) of the idle drawing: every pose is drawn at idle's pixel scale and stands where idle stands."""
    from production import profpose
    r = profpose.info("idle")
    return float(r["size"][0]), float(r["size"][1]), float(r["foot"][0])


@lru_cache(maxsize=640)
def _v2(pose: str, vis: str, mirror: bool, height: int, blink: float):
    """(sprite, shadow, foot) of `pose` (any of the prof's 81, production/profpose.py) with mouth `vis` and the eyelids `blink`
    closed, drawn at the scale where idle is `height` px tall. foot = (x, y) of the feet centre in the sprite."""
    from PIL import ImageFilter
    from production import eyes, profpose
    hi = profpose.composed(pose, vis, SHORT_BLEND)
    if blink > 0.02:
        lid = eyes.lid("prof", pose, blink)
        if lid is not None:
            hi = hi.copy()
            hi.alpha_composite(lid)
    if mirror:
        hi = hi.transpose(Image.FLIP_LEFT_RIGHT)
    k = height / _idle_ref()[1]
    sp = hi.resize((max(1, round(hi.width * k)), max(1, round(hi.height * k))), Image.LANCZOS)
    sh = Image.new("RGBA", sp.size, (0, 0, 0, 0))
    sh.putalpha(sp.getchannel("A").point(lambda v: int(v * 0.38)).filter(ImageFilter.GaussianBlur(10)))
    fx, fy = profpose.info(pose)["foot"]
    return sp, sh, ((hi.width - fx) * k if mirror else fx * k, fy * k)


def draw2(im: Image.Image, pose: str, vis: str, mirror: bool, cx: int, t: float, age: float, walk: float, lvl: float,
          frame_h: int, blink: float = 0.0, nod: float = 0.0, base_h: int = V2_H) -> None:
    """Teacher v2 in a Short: same entrance / punch / breathing / hop / voice bob as `draw`, plus a nod dip on long words. Every pose
    stands where idle stands (same feet, same scale), so a pose with raised arms or a stool does not shrink or jump."""
    scale, dy = motion(t, age, walk, lvl, pose)
    h = max(40, int(round(base_h * scale / 4)) * 4)
    sp, sh, (fx, fy) = _v2(V2_POSE.get(pose, pose), vis, mirror, h, round(blink, 1))
    iw, ih, ifx = _idle_ref()
    k = h / ih
    off = (ifx - iw / 2) * k
    foot_x = cx + (-off if mirror else off)                       # idle's feet, with idle centred on cx (as before)
    from production import profpose
    ify = profpose.info("idle")["foot"][1]
    foot_y = frame_h - int(h * V2_SHOW) + ify * k + int(round(dy + nod))
    x, y = int(round(foot_x - fx)), int(round(foot_y - fy))
    if im is not None:                                            # im=None: only where his fingertip will be (nothing drawn)
        im.paste(sh, (x + 4, y + 10), sh)
        im.paste(sp, (x, y), sp)
    inf = profpose.info(V2_POSE.get(pose, pose))
    if inf.get("tip"):                                            # the pointing fingertip on screen (for a pointer stick to the card)
        kk = fy / inf["foot"][1]
        tx_ = inf["tip"][0] * kk
        return (x + (sp.width - tx_ if mirror else tx_), y + inf["tip"][1] * kk)
    return None
