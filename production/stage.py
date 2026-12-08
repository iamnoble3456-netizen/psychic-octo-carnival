"""The long-form stage: where the full-body teacher (production/teacher2.py) stands, how he walks to the side being talked about, how his
stick reaches the exact item being said, his mouth (visemes) and the small camera moves that keep the picture changing every 2-3 s.

Side rule (the human, 2026-12-06): "avoid staying in the wrong side while talking about the other side". The teacher stands on side L or R;
the content panel is on the other side. In a pair scene the teacher stands next to the card being spoken about: x (left card) -> L,
y (right card) -> R. Other scenes alternate sides so he moves around. A side change is a short walk (walk1-3 cycle) while the panel slides.
Pointing: when a line has a target, he points (point or point_up, whichever matches the angle) and a wooden stick runs from his fingertip
to the target; it grows out with an overshoot, taps once and the target gets a chalk circle."""
import math
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from production import profpose as PP
from production import teacher2 as T2

W, H = 1920, 1080
FOOT_Y = H - 16
REF_SCREEN_H = 790                      # the idle pose's height on screen
SIDE_CX = {"L": 330, "R": 1590}
PANELS = {"L": (700, 120, 1830, 870), "R": (90, 120, 1220, 870)}
CAPS = {"L": (700, 1830), "R": (90, 1220)}
WALK_SEC = 0.9
STICK_MAX = 820
STICK_GROW = 0.28
GESTURES = ["explain", "explain2", "idle", "think", "explain", "shrug", "explain2", "book"]


def ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def out_back(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


@lru_cache(maxsize=1)
def k_ref() -> float:
    return REF_SCREEN_H / T2.rig()["poses"]["idle"]["size"][1]


def panel_at(side_mix: float) -> tuple[int, int, int, int]:
    """Panel box for side_mix 0 (teacher L) .. 1 (teacher R)."""
    a, b = PANELS["L"], PANELS["R"]
    return tuple(int(round(a[i] + (b[i] - a[i]) * side_mix)) for i in range(4))


def caps_at(side_mix: float) -> tuple[int, int]:
    a, b = CAPS["L"], CAPS["R"]
    return int(a[0] + (b[0] - a[0]) * side_mix), int(a[1] + (b[1] - a[1]) * side_mix)


@lru_cache(maxsize=160)
def _body(pose: str, mirror: bool, hq: int) -> Image.Image:
    im = PP.img(pose)                                   # all 81 prof poses (teacher2 + assets/rig/prof)
    k = hq / 1000.0 * k_ref()
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    return im.transpose(Image.FLIP_LEFT_RIGHT) if mirror else im


@lru_cache(maxsize=160)
def _shadow(pose: str, mirror: bool, hq: int, nohand: bool = False) -> Image.Image:
    sp = _body_nohand(pose, mirror, hq) if nohand else _body(pose, mirror, hq)
    sh = Image.new("RGBA", sp.size, (0, 0, 0, 0))
    sh.putalpha(sp.getchannel("A").point(lambda v: int(v * 0.35)).filter(ImageFilter.GaussianBlur(9)))
    return sh


@lru_cache(maxsize=600)
def _mouth(pose: str, vis: str, mirror: bool, hq: int):
    p = PP.mouth(pose, vis)                             # blended (own moustache kept) when PP.BLEND
    if not p:
        return None
    m, x, y = p
    k = hq / 1000.0 * k_ref()
    mm = m.resize((max(1, round(m.width * k)), max(1, round(m.height * k))), Image.LANCZOS)
    sx, sy = x * k, y * k
    if mirror:
        bw = _body(pose, mirror, hq).width
        mm = mm.transpose(Image.FLIP_LEFT_RIGHT)
        sx = bw - sx - mm.width
    return mm, int(round(sx)), int(round(sy))


@lru_cache(maxsize=200)
def _lids(pose: str, closed: float, mirror: bool, hq: int):
    """The blinking eyelids (production/eyes.py) at the body's size; None for poses that do not blink."""
    from production import eyes
    lay = eyes.lid("prof", pose, closed)
    if lay is None:
        return None
    k = hq / 1000.0 * k_ref()
    lay = lay.resize((max(1, round(lay.width * k)), max(1, round(lay.height * k))), Image.LANCZOS)
    return lay.transpose(Image.FLIP_LEFT_RIGHT) if mirror else lay


def motion(t_vis: float, age: float, lvl: float, pose: str, walk: float) -> tuple[float, float]:
    """(scale multiplier, dy): entrance pop, punch on pose change, breathing, voice bob, walk bounce."""
    if t_vis < 0.4:
        e = out_back(t_vis / 0.4)
        return 0.55 + 0.45 * e, (1 - e) * 120
    s = 1 + 0.05 * max(0.0, 1 - age / 0.18) ** 2 + 0.010 * math.sin(2 * math.pi * t_vis / 2.6)
    dy = -4 * min(max(lvl, 0.0), 1.2)
    if 0 < walk < 1:
        dy -= 14 * abs(math.sin(math.pi * walk * 4))
    return s, dy


def placement(pose: str, mirror: bool, cx: float, scale: float, dy: float):
    """(hq, x, y) of the sprite's top-left so that its feet centre sits at (cx, FOOT_Y + dy)."""
    hq = int(round(1000 * scale / 8)) * 8
    r = PP.info(pose)
    k = hq / 1000.0 * k_ref()
    fx, fy = r["foot"]
    bw = round(r["size"][0] * k)
    fxs = fx * k if not mirror else bw - fx * k
    return hq, int(round(cx - fxs)), int(round(FOOT_Y + dy - fy * k))


def tip_screen(pose: str, mirror: bool, cx: float, scale: float = 1.0, dy: float = 0.0):
    r = PP.info(pose)
    if "tip" not in r:
        return None
    hq, x, y = placement(pose, mirror, cx, scale, dy)
    k = hq / 1000.0 * k_ref()
    tx, ty = r["tip"]
    bw = round(r["size"][0] * k)
    return (x + (bw - tx * k if mirror else tx * k), y + ty * k)


def choose_point(mirror: bool, cx: float, aim) -> str:
    """The pointing pose whose arm + wrist can aim the held stick at the target with the least correction."""
    return best_grip(mirror, cx, aim)[0]


def choose_point_old(mirror: bool, cx: float, aim) -> str:
    """(v1) point or point_up: the one whose arm direction is closest to the direction of the target."""
    best, bd = "point", 1e9
    for p in T2.POINTING:
        if p not in T2.rig()["poses"] or "tip" not in T2.rig()["poses"][p]:
            continue
        tip = tip_screen(p, mirror, cx)
        foot = T2.rig()["poses"][p]["foot"]
        r = T2.rig()["poses"][p]
        k = k_ref()
        sh = (cx, FOOT_Y - r["size"][1] * k * 0.72)                    # roughly the shoulder
        arm = math.atan2(tip[1] - sh[1], tip[0] - sh[0])
        want = math.atan2(aim[1] - sh[1], aim[0] - sh[0])
        d = abs(math.atan2(math.sin(arm - want), math.cos(arm - want)))
        if d < bd:
            best, bd = p, d
    return best


# ---- the pointer grip (the human, 2026-12-06: "the man isn't holding the stick like real life"; then "the cutting ... when it points
# needs to be good and complete polished") ---------------------------------------------------------------------------------------------
# Layers like a 2D animation rig: body with only its own hand removed (the drawn sleeve and white cuff stay) -> the stick (through the
# fist, a short tail behind it) -> the gripping hand from the human's hands sheet, cut at the wrist with a short stub behind it -> the
# sleeve end and cuff again on top, so the wrist goes INTO the sleeve at any bend instead of meeting a cut edge.
HANDS = T2.SRC / "hands.jpg"
GRIP = {"cell": (352, 352, 676, 676),          # hands.jpg, middle cell: hand holding a thin pointer
        "wrist": (411, 570),                   # where the skin leaves the sheet's own cuff (centre of the wrist), sheet pixels
        "grip": (513, 570),                    # where the stick passes through the fist
        "axis": -6.0,                          # wrist -> knuckles direction, degrees (image y down)
        "channel": -55.5,                      # direction of the stick in the drawing
        "wrist_h": 70.0}                       # wrist thickness at the cut, sheet pixels
STUB = 14                                      # px of wrist added behind the cut (hidden in the sleeve, shows when the wrist bends)
ARMS = {"point": {"cuff": (465.3, 426.3), "deg": 0.0, "cuff_h": 46.0},       # sprite pixels (assets/teacher2), centroid of the cuff
        "point_up": {"cuff": (457.6, 328.6), "deg": -38.0, "cuff_h": 46.0}}  # white measured on the sprite
WRIST_FILL = 0.80                              # the wrist fills this much of the cuff opening (a hand slightly thinner than the cuff)
TUCK = 4.0                                     # the wrist cut sits this far inside the cuff (towards the elbow)
CUFF_HALF = 6.0                                # half width of the cuff band along the arm
WRIST_MAX = 45.0
FLIP_PENALTY = 10.0                            # prefer the normal grip; the mirrored grip (stick angled down) only when it is clearly better
TAIL = 0.45                                    # stick behind the fist, in hand lengths
SLIP = 15.0                                    # degrees the stick may sit off the drawn channel in a loose fist (no turned-over hand needed)


def _rot(v, deg):
    a = math.radians(deg)
    return (v[0] * math.cos(a) - v[1] * math.sin(a), v[0] * math.sin(a) + v[1] * math.cos(a))


def _arm_frame(shape, arm):
    """(along, perp) of every sprite pixel relative to the cuff centre, along the forearm."""
    H_, W_ = shape
    yy, xx = np.mgrid[0:H_, 0:W_]
    d = (math.cos(math.radians(arm["deg"])), math.sin(math.radians(arm["deg"])))
    rx, ry = xx - arm["cuff"][0], yy - arm["cuff"][1]
    return rx * d[0] + ry * d[1], -rx * d[1] + ry * d[0]


@lru_cache(maxsize=1)
def _grip_canon():
    """The gripping hand without the sheet's cuff: keyed, its drawn stick cut away outside the hand, cut square at the wrist with a STUB
    of wrist behind the cut, edge-polished, rotated so wrist->knuckles points right (0 deg).
    -> (RGBA image, wrist point, grip point, channel angle) in that image."""
    from production import identity
    cell = Image.open(HANDS).convert("RGB").crop(GRIP["cell"])
    t = np.array(identity.key_green(cell))
    rgb = t[..., :3].astype("int32")
    ox, oy = GRIP["cell"][:2]
    wx, wy = GRIP["wrist"][0] - ox, GRIP["wrist"][1] - oy
    skin = (rgb[..., 0] > 190) & (rgb[..., 1] > 130) & (rgb[..., 0] - rgb[..., 2] > 25)
    keep = Image.fromarray((skin & (t[..., 3] > 100)).astype("uint8") * 255).filter(ImageFilter.MaxFilter(15))
    t[..., 3] = np.minimum(t[..., 3], np.asarray(keep))
    # square cut at the wrist (perpendicular to the hand axis), then a stub: the cut column repeated behind it
    H_, W_ = t.shape[:2]
    yy, xx = np.mgrid[0:H_, 0:W_]
    ax = (math.cos(math.radians(GRIP["axis"])), math.sin(math.radians(GRIP["axis"])))
    along = (xx - wx) * ax[0] + (yy - wy) * ax[1]
    t[..., 3] = np.where(along < 0, 0, t[..., 3])
    im = polish_hand(Image.fromarray(t, "RGBA"))
    big = Image.new("RGBA", (im.width * 2, im.height * 2), (0, 0, 0, 0))
    big.paste(im, (im.width // 2, im.height // 2))
    ctr = (big.width / 2, big.height / 2)
    c = (wx + im.width // 2, wy + im.height // 2)
    g = (GRIP["grip"][0] - ox + im.width // 2, GRIP["grip"][1] - oy + im.height // 2)
    rot = -GRIP["axis"]
    big = big.rotate(-rot, resample=Image.BICUBIC, center=ctr)
    def mv(p):
        d = _rot((p[0] - ctr[0], p[1] - ctr[1]), rot)
        return (ctr[0] + d[0], ctr[1] + d[1])
    c, g = mv(c), mv(g)
    a = np.array(big)
    col = int(round(c[0])) + 1                                   # first full column of wrist after the cut
    src = a[:, col:col + 1, :].copy()
    for k in range(1, STUB + 2):
        x = col - k
        if x < 0:
            break
        a[:, x:x + 1, :] = np.where(src[..., 3:4] > a[:, x:x + 1, 3:4], src, a[:, x:x + 1, :])
    big = Image.fromarray(a, "RGBA")
    bb = big.getbbox()
    big = big.crop(bb)
    c, g = (c[0] - bb[0], c[1] - bb[1]), (g[0] - bb[0], g[1] - bb[1])
    return big, c, g, GRIP["channel"] - GRIP["axis"]


def polish_hand(im: Image.Image) -> Image.Image:
    return T2.polish(im)


def _hand_scale(arm) -> float:
    return arm["cuff_h"] * WRIST_FILL / GRIP["wrist_h"]


@lru_cache(maxsize=8)
def _body_nohand_hi(pose: str) -> Image.Image:
    """The pose at sprite resolution with only its own hand removed: everything past the cuff band except the cuff's white and its ink."""
    im = T2._pose_img(pose).copy()
    arm = ARMS[pose]
    a = np.array(im)
    along, perp = _arm_frame(a.shape[:2], arm)
    # the old hand = the piece of the figure past the cuff that is joined to it (flood fill), so a raised finger is taken whole and the
    # hair or head next to it is never touched
    past = (a[..., 3] > 8) & (along > CUFF_HALF + 1) & (along < 260)
    m = Image.fromarray(past.astype("uint8") * 255).copy()          # own buffer: floodfill cannot write into a numpy view
    d = (math.cos(math.radians(arm["deg"])), math.sin(math.radians(arm["deg"])))
    seed = (int(round(arm["cuff"][0] + d[0] * (CUFF_HALF + 10))), int(round(arm["cuff"][1] + d[1] * (CUFF_HALF + 10))))
    ImageDraw.floodfill(m, seed, 128)
    hand = Image.fromarray((np.asarray(m) == 128).astype("uint8") * 255).filter(ImageFilter.MaxFilter(5))
    cut = (np.asarray(hand) > 0) & (along > CUFF_HALF + 1)
    a[..., 3] = np.where(cut, 0, a[..., 3])
    return Image.fromarray(a, "RGBA")


@lru_cache(maxsize=8)
def _cuff_hi(pose: str) -> Image.Image:
    """Sleeve end + cuff of the hand-less body (drawn again over the new hand, so the wrist goes into the sleeve)."""
    a = np.array(_body_nohand_hi(pose))
    arm = ARMS[pose]
    along, perp = _arm_frame(a.shape[:2], arm)
    keep = (along > -34) & (along <= CUFF_HALF + 1) & (np.abs(perp) < arm["cuff_h"] / 2 + 14)
    a[..., 3] = np.where(keep, a[..., 3], 0)
    return Image.fromarray(a, "RGBA")


@lru_cache(maxsize=160)
def _body_nohand(pose: str, mirror: bool, hq: int) -> Image.Image:
    im = _body_nohand_hi(pose)
    k = hq / 1000.0 * k_ref()
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    return im.transpose(Image.FLIP_LEFT_RIGHT) if mirror else im


@lru_cache(maxsize=160)
def _cuff(pose: str, mirror: bool, hq: int) -> Image.Image:
    im = _cuff_hi(pose)
    k = hq / 1000.0 * k_ref()
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    return im.transpose(Image.FLIP_LEFT_RIGHT) if mirror else im


def _attach(arm):
    t = _rot((-TUCK, 0.0), arm["deg"])
    return (arm["cuff"][0] + t[0], arm["cuff"][1] + t[1])


def grip_plan(pose: str, flip: bool, aim_local) -> tuple[float, float, tuple[float, float]]:
    """(wrist bend, residual, grip point) in the pose's local sprite space for a target at aim_local."""
    canon, c, g, chan = _grip_canon()
    arm = ARMS[pose]
    sc = _hand_scale(arm)
    off = ((g[0] - c[0]) * sc, (g[1] - c[1]) * sc * (-1 if flip else 1))
    ch = -chan if flip else chan
    at = _attach(arm)
    w = 0.0
    for _ in range(3):                                            # the grip point moves with the bend: settle it
        gp = _rot(off, arm["deg"] + w)
        G_ = (at[0] + gp[0], at[1] + gp[1])
        alpha = math.degrees(math.atan2(aim_local[1] - G_[1], aim_local[0] - G_[0]))
        w = max(-WRIST_MAX, min(WRIST_MAX, alpha - arm["deg"] - ch))
    gp = _rot(off, arm["deg"] + w)
    G_ = (at[0] + gp[0], at[1] + gp[1])
    alpha = math.degrees(math.atan2(aim_local[1] - G_[1], aim_local[0] - G_[0]))
    res = abs(alpha - (arm["deg"] + w + ch))
    return w, res, G_


def to_local(pose: str, mirror: bool, cx: float, p, scale: float = 1.0, dy: float = 0.0):
    hq, x, y = placement(pose, mirror, cx, scale, dy)
    k = hq / 1000.0 * k_ref()
    bw = round(PP.info(pose)["size"][0] * k)
    lx = (p[0] - x) / k if not mirror else (bw - (p[0] - x)) / k
    return (lx, (p[1] - y) / k)


def to_screen(pose: str, mirror: bool, cx: float, p, scale: float = 1.0, dy: float = 0.0):
    hq, x, y = placement(pose, mirror, cx, scale, dy)
    k = hq / 1000.0 * k_ref()
    bw = round(PP.info(pose)["size"][0] * k)
    return (x + (bw - p[0] * k if mirror else p[0] * k), y + p[1] * k)


def best_grip(mirror: bool, cx: float, aim) -> tuple[str, bool]:
    """Pose + grip (normal or flipped) that needs the least correction to aim the stick at `aim`."""
    best, bs = ("point", False), 1e9
    for pose in ARMS:
        if pose not in T2.rig()["poses"]:
            continue
        al = to_local(pose, mirror, cx, aim)
        for flip in ((False, True) if pose == "point" else (False,)):     # a raised arm never holds the stick angled down
            w, res, _ = grip_plan(pose, flip, al)
            score = max(0.0, res - SLIP) + abs(w) * 0.15 + (FLIP_PENALTY if flip else 0)
            if score < bs:
                best, bs = (pose, flip), score
    return best


def draw_grip(im: Image.Image, pose: str, flip: bool, mirror: bool, cx: float, scale: float, dy: float, aim, grow: float, tap: float):
    """Stick (under) + gripping hand + sleeve end and cuff (over) for a pointing pose whose own hand was removed.
    Returns the stick's end on screen."""
    canon, c, g, chan = _grip_canon()
    arm = ARMS[pose]
    al = to_local(pose, mirror, cx, aim, scale, dy)
    w, _, G_l = grip_plan(pose, flip, al)
    hq, x, y = placement(pose, mirror, cx, scale, dy)
    k = hq / 1000.0 * k_ref()
    sc = _hand_scale(arm) * k                                       # hand: sheet -> screen
    hand = canon.resize((max(1, round(canon.width * sc)), max(1, round(canon.height * sc))), Image.LANCZOS)
    cc = (c[0] * sc, c[1] * sc)
    if flip:
        hand = hand.transpose(Image.FLIP_TOP_BOTTOM)
        cc = (cc[0], hand.height - cc[1])
    theta = arm["deg"] + w                                          # local (unmirrored) rotation of the hand axis
    big = Image.new("RGBA", (hand.width * 3, hand.height * 3), (0, 0, 0, 0))
    big.paste(hand, (hand.width, hand.height))
    ctr = (big.width / 2, big.height / 2)
    cc = (cc[0] + hand.width, cc[1] + hand.height)
    big = big.rotate(-theta, resample=Image.BICUBIC, center=ctr)
    d_ = _rot((cc[0] - ctr[0], cc[1] - ctr[1]), theta)
    cc = (ctr[0] + d_[0], ctr[1] + d_[1])
    if mirror:
        big = big.transpose(Image.FLIP_LEFT_RIGHT)
        cc = (big.width - cc[0], cc[1])
    S_ = to_screen(pose, mirror, cx, _attach(arm), scale, dy)
    G_ = to_screen(pose, mirror, cx, G_l, scale, dy)
    # stick first (under the hand): from a tail behind the fist, through the grip, out to the target
    dx, dy_ = aim[0] - G_[0], aim[1] - G_[1]
    L = math.hypot(dx, dy_) or 1.0
    ux, uy = dx / L, dy_ / L
    hand_len = canon.width * sc
    full = min(L, STICK_MAX)
    ln = full * grow + 14 * tap
    tail = TAIL * hand_len
    s0 = (G_[0] - ux * tail, G_[1] - uy * tail)
    e = (G_[0] + ux * ln, G_[1] + uy * ln)
    draw_pointer(im, s0, e, k, tip=grow > 0.05)
    im.paste(big, (int(round(S_[0] - cc[0])), int(round(S_[1] - cc[1]))), big)
    cf = _cuff(pose, mirror, hq)
    im.paste(cf, (x, y), cf)
    return e


def draw_pointer(im: Image.Image, s0, e, k: float, tip: bool = True) -> None:
    """A turned wooden pointer from s0 (butt) to e (tip): ink edge, wood, a highlight along one side, a thinner tip with a chalk-white cap,
    drawn 2x and scaled down so the edges are smooth."""
    S2 = 2
    x0, y0 = min(s0[0], e[0]) - 30, min(s0[1], e[1]) - 30
    x1, y1 = max(s0[0], e[0]) + 30, max(s0[1], e[1]) + 30
    W_, H_ = int(x1 - x0) + 1, int(y1 - y0) + 1
    lay = Image.new("RGBA", (W_ * S2, H_ * S2), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    p = lambda q: ((q[0] - x0) * S2, (q[1] - y0) * S2)
    a, b = p(s0), p(e)
    L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    nx, ny = -uy, ux
    wb = max(5.0, 7.5 * k / 0.88) * S2                              # butt width; the tip is 60 % of it
    wt = wb * 0.6
    def quad(w0, w1, inset=0.0):
        return [(a[0] + nx * (w0 / 2 - inset), a[1] + ny * (w0 / 2 - inset)), (b[0] + nx * (w1 / 2 - inset), b[1] + ny * (w1 / 2 - inset)),
                (b[0] - nx * (w1 / 2 - inset), b[1] - ny * (w1 / 2 - inset)), (a[0] - nx * (w0 / 2 - inset), a[1] - ny * (w0 / 2 - inset))]
    d.polygon(quad(wb + 5 * S2, wt + 5 * S2), fill=(38, 20, 8, 255))
    d.ellipse([a[0] - (wb / 2 + 2.5 * S2), a[1] - (wb / 2 + 2.5 * S2), a[0] + wb / 2 + 2.5 * S2, a[1] + wb / 2 + 2.5 * S2], fill=(38, 20, 8, 255))
    d.polygon(quad(wb, wt), fill=(140, 88, 44, 255))
    d.ellipse([a[0] - wb / 2, a[1] - wb / 2, a[0] + wb / 2, a[1] + wb / 2], fill=(112, 68, 32, 255))
    hl = [(a[0] + nx * wb * 0.22, a[1] + ny * wb * 0.22), (b[0] + nx * wt * 0.22, b[1] + ny * wt * 0.22)]
    d.line(hl, fill=(196, 140, 86, 255), width=max(2, int(wb * 0.18)))
    if tip:
        r = wt / 2 + 3 * S2
        d.ellipse([b[0] - r, b[1] - r, b[0] + r, b[1] + r], fill=(250, 246, 232, 255), outline=(38, 20, 8, 255), width=2 * S2)
    lay = lay.resize((W_, H_), Image.LANCZOS)
    im.paste(lay, (int(round(x0)), int(round(y0))), lay)


def draw_stick(im: Image.Image, a, b, grow: float, tap: float) -> tuple[float, float]:
    """Wooden pointer from a (fingertip) towards b; returns the tip position."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy)
    if L < 5 or grow <= 0:
        return a
    ux, uy = dx / L, dy / L
    full = min(L, STICK_MAX)
    ln = full * grow + 14 * tap
    s0 = (a[0] - ux * 14, a[1] - uy * 14)
    e = (a[0] + ux * ln, a[1] + uy * ln)
    d = ImageDraw.Draw(im)
    d.line([s0, e], fill=(40, 22, 10), width=13)
    d.line([s0, e], fill=(150, 98, 52), width=8)
    d.line([(s0[0] - uy * 2, s0[1] + ux * 2), (e[0] - uy * 2, e[1] + ux * 2)], fill=(196, 140, 84), width=2)
    d.ellipse([e[0] - 7, e[1] - 7, e[0] + 7, e[1] + 7], fill=(250, 246, 232), outline=(40, 22, 10), width=2)
    return e


RING_PAD = (22, 18)                            # the chalk ring runs this far outside the item's box (x, y)
TEXT_GAP = 10                                  # a text target's stick tip stops this far before the first letter


def chalk_ring(im: Image.Image, box, k: float, col=(250, 205, 40)) -> None:
    """A hand-drawn chalk ellipse around box, drawn on as k goes 0..1."""
    if k <= 0:
        return
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = (x1 - x0) / 2 + RING_PAD[0], (y1 - y0) / 2 + RING_PAD[1]
    n = 60
    pts = []
    for i in range(int(n * min(k, 1.0) * 1.08) + 1):
        a = -math.pi * 0.6 + 2 * math.pi * 1.08 * i / n
        wob = 1 + 0.03 * math.sin(i * 1.7)
        pts.append((cx + rx * wob * math.cos(a), cy + ry * wob * math.sin(a)))
    if len(pts) > 1:
        ImageDraw.Draw(im).line(pts, fill=col, width=7, joint="curve")


def draw_teacher(im: Image.Image, st: dict) -> None:
    """st: pose, vis, mirror, cx, t_vis, age, lvl, walk (0..1 or -1), aim ([x, y] or None), aim_age."""
    pose, mirror = st["pose"], st["mirror"]
    s, dy = motion(st["t_vis"], st["age"], st["lvl"], pose, st.get("walk", -1))
    dy += st.get("nod", 0.0)                                            # style 2: a small dip on stressed words
    hq, x, y = placement(pose, mirror, st["cx"], s, dy)
    aim = st.get("aim")
    gripping = bool(aim) and pose in ARMS
    sp = _body_nohand(pose, mirror, hq) if gripping else _body(pose, mirror, hq)
    sh = _shadow(pose, mirror, hq, gripping)
    im.paste(sh, (x + 5, y + 10), sh)
    im.paste(sp, (x, y), sp)
    m = _mouth(pose, st.get("vis", "rest"), mirror, hq)
    if m:
        mm, mx, my = m
        im.paste(mm, (x + mx, y + my), mm)
    lid = _lids(pose, st.get("blink", 0.0), mirror, hq) if st.get("blink", 0.0) > 0.02 else None
    if lid:
        im.paste(lid, (x, y), lid)
    if gripping:
        g = out_back(st["aim_age"] / STICK_GROW)
        ta = st.get("tap_age", st["aim_age"])                         # taps again every time the ring is re-drawn
        tap = max(0.0, math.sin(math.pi * (ta - 0.45) / 0.22)) if 0.45 < ta < 0.67 else 0.0
        flip = best_grip(mirror, st["cx"], aim)[1]
        draw_grip(im, pose, flip, mirror, st["cx"], s, dy, aim, g, tap)


def aim_point(box, side: str, text: bool = False) -> tuple[float, float]:
    """Where the stick ends, at mid height on the side facing the teacher: a picture or card is touched just inside its near edge; a line of
    text is touched in the ring's margin right before its first letter, so the tip never covers the words."""
    x0, y0, x1, y1 = box
    cy = (y0 + y1) / 2
    inset = -TEXT_GAP if text else min(60, (x1 - x0) * 0.18)
    return (x0 + inset, cy) if side == "L" else (x1 - inset, cy)
