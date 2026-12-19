"""Marie as the MAIN Short host (Niche B and any short that names host="marie").

Unlike production/short_duo.py (a brief pop-in / tag beside the prof), this draws Dr. Marie Curie-ous full-height on the
bottom edge of a 1080x1920 Short the way teacher.draw2 draws the prof: same motion language (entrance, punch, breathing,
hop, voice bob, nod), same left-of-centre stage position, her own lip-synced mouth via rig.compose("marie", pose, vis).
Poses are her catalog ids; timeline hints left/right map to her point pose with mirroring (same rule as teacher.pose_for)."""
from __future__ import annotations

from functools import lru_cache

HOST_H = 760                     # full-figure height: her head stays BELOW the 2-line caption block (CAP_Y 925), never covering the words
HOST_X = 440                     # default centre x (left of centre, cards on the right)
HOST_X_FOR = {("point", True): 400, ("point", False): 700, ("wave", False): 540}
SHOW = 0.98                      # almost the whole figure above the bottom edge (full-body, not waist-up)

# timeline pose hint -> Marie catalog pose (must exist in assets/rig/marie)
POSE_MAP = {
    "idle": "idle",
    "explain": "explain",
    "left": "point",
    "right": "point",
    "point": "point",
    "shrug": "shrug",
    "wave": "wave",
    "shock": "shock",
    "setup": "explain",
    "fact": "explain",
    "joke": "shrug",
    "hook": "shock",
    "outro": "wave",
    "talk": "talk_hands",
    "hips": "hands_hips",
    "finger": "finger_up",
}


def resolve(pose: str) -> str:
    """Timeline / choreo pose id -> a drawable Marie pose."""
    from production.duo import marie_pose
    p = POSE_MAP.get(pose, pose)
    return marie_pose(p)


def pose_for(kind: str, hint: str = "") -> tuple[str, bool]:
    """(pose, mirror) for a sentence: same rules as teacher.pose_for, on Marie's catalog."""
    if kind in ("hook", "joke"):
        return "shock", False
    if hint == "shrug":
        return "shrug", False
    if hint in ("left", "right"):
        return "point", hint == "left"          # raised arm on her viewer-right; mirror to aim at the left card
    if hint in POSE_MAP:
        return resolve(hint), False
    return "idle", False


def host_x(pose: str, mirror: bool) -> int:
    return HOST_X_FOR.get((pose, mirror), HOST_X)


@lru_cache(maxsize=400)
def _sprite(pose: str, vis: str, mirror: bool, height: int, blink: float = 0.0):
    """(sprite, shadow, foot) of Marie at `height` px tall; foot = (x, y) of her feet centre in the scaled sprite."""
    from PIL import Image, ImageFilter
    from production import eyes, rig
    im = rig.compose("marie", pose, vis)
    if blink > 0.02:
        lid = eyes.lid("marie", pose, blink)
        if lid is not None:
            im = im.copy()
            im.alpha_composite(lid)
    if mirror:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    k = height / im.height
    sp = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    sh = Image.new("RGBA", sp.size, (0, 0, 0, 0))
    sh.putalpha(sp.getchannel("A").point(lambda v: int(v * 0.38)).filter(ImageFilter.GaussianBlur(10)))
    import json
    from pathlib import Path
    from config import settings as S
    meta = json.loads((S.ROOT / "assets" / "rig" / "marie" / f"{pose}.json").read_text(encoding="utf-8"))
    fx, fy = meta["foot"]
    if mirror:
        fx = meta["size"][0] - fx
    return sp, sh, (fx * k, fy * k)


def draw(im, pose: str, vis: str, mirror: bool, cx: int, t: float, age: float, walk: float, lvl: float,
         frame_h: int, blink: float = 0.0, nod: float = 0.0, base_h: int = HOST_H) -> None:
    """Paste Marie onto `im` (feet on the bottom edge) with the teacher's motion: entrance, punch, breathing, hop, voice bob, nod."""
    from production import teacher
    pose = resolve(pose)
    scale, dy = teacher.motion(t, age, walk, lvl, pose)
    h = max(40, int(round(base_h * scale / 4)) * 4)
    sp, sh, (fx, fy) = _sprite(pose, vis, mirror, h, round(blink, 1))
    foot_y = frame_h - int(h * (1.0 - SHOW)) + int(round(dy + nod))
    x, y = int(round(cx - fx)), int(round(foot_y - fy))
    im.paste(sh, (x + 4, y + 10), sh)
    im.paste(sp, (x, y), sp)


def short_pose(cur: dict, lt: list[dict], t: float, pose: str, mirror: bool) -> tuple[str, bool]:
    """Marie's pose at t in a Short: choreo.marie_line on every speaking beat, reactions in pauses (mirror of diffshort.short_pose)."""
    from production import choreo, rig as R
    if cur.get("kind") == "bell":
        return pose, mirror
    start, end = cur["start"], cur["end"]
    line = {"say": cur["text"]}
    if t > end + 0.08:
        nxt = next((x for x in lt if x["start"] > start), None)
        if nxt and nxt["start"] - end >= choreo.REACT_GAP and t < nxt["start"] - 0.1:
            return choreo.listener("marie", line, int(start * 10)), mirror
        t = end
    k = int(max(0.0, t - start) / choreo.CADENCE)
    if pose == "point":
        if k % 2 == 0:
            return pose, mirror
        k //= 2
    if pose == "shock" and t - start < 0.6:
        return pose, mirror
    first = [pose] if pose not in ("idle", "shock", "point") else []
    seq = first + [choreo.marie_line(line, int(start * 10) + j) for j in range(6)]
    mouths = {pk for pk, v in R.rig("marie")["poses"].items() if v.get("mouth")}
    out, seen = [], set()
    for p in seq:
        if p in mouths and p not in seen:
            out.append(p); seen.add(p)
    if not out:
        out = ["explain"]
    return out[k % len(out)], mirror
