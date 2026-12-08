"""Dr. Marie Curie-ous in the Shorts (the human, 2026-12-08), brief and only where she helps:

- `pop`  (Myth or fact, niche a1): while the prof states the first myth she slides in from the right edge, arms crossed, then a
  facepalm, silent, 2-4 s, and slides out before he gives the fact. A sceptical beat, not a detour.
- `tag`  (What's the difference, niches a and a2): those Shorts are dense side-by-side comparisons, so the prof stays SOLO for the
  whole comparison. On about one Short in two she pops in at the very end with a dry one-line tag (her voice), only when it fits under
  the Short's max length without dropping a pair. He is caught off guard, then laughs.
- Never more than one Marie moment in a Short; never during the photos' side-by-side.
"""
from __future__ import annotations

import json
import math
import zlib

from config import settings as S

TAGS = [
    "He practised that one in the mirror.",
    "Ten points to the professor. Maybe eight.",
    "I knew that. I just let him say it.",
    "Now he will be unbearable at dinner.",
    "Write that down. He will test you on it.",
    "He has been waiting all week to say that.",
    "And he still cannot find his glasses.",
    "Class dismissed. He is late for dinner again.",
    "That one took him three cups of tea.",
    "He will tell that story again tomorrow.",
    "Not bad, Professor. Not bad at all.",
    "I told him that one yesterday.",
]
POP_POSES = ("arms_crossed", "facepalm")        # sceptical, then the eye-roll beat
POP_MIN, POP_MAX = 2.0, 4.0                     # s on screen (the human: a 2-4 s interrupt)
SLIDE = 0.25                                    # s to slide in / out
CX = 880                                        # her feet x in the 1080-wide Short (the prof stands left of centre)
USED = S.WORK / "short_duo_used.json"
CADENCE = 1.2                                   # s between her poses while she talks (a tag is 2-3 s)


def want_tag(name: str) -> bool:
    """About one Short in two (stable per video name), so she stays a surprise."""
    return zlib.crc32(name.encode()) % 2 == 0


def pick_tag(name: str) -> str:
    """A tag not used in the last half of the rotation (work/short_duo_used.json)."""
    used = json.loads(USED.read_text(encoding="utf-8")) if USED.exists() else []
    recent = set(used[-len(TAGS) // 2:])
    fresh = [x for x in TAGS if x not in recent] or TAGS
    tag = fresh[zlib.crc32(name.encode()) % len(fresh)]
    USED.parent.mkdir(parents=True, exist_ok=True)
    USED.write_text(json.dumps((used + [tag])[-50:], indent=1), encoding="utf-8")
    return tag


def pop_window(item: dict) -> tuple[float, float]:
    """(t0, t1) of the sceptical pop-in over a myth line: in after 0.35 s, out by the next line + 0.2 s, 2-4 s long."""
    t0 = item["start"] + 0.35
    t1 = min(t0 + POP_MAX, max(t0 + POP_MIN, item.get("next", item["end"]) + 0.2))
    return t0, t1


def slide(t: float, t0: float, t1: float) -> float:
    """0 (off screen) .. 1 (in place): ease-out-back in, ease-in out."""
    from production import teacher
    if t < t0 or t > t1:
        return 0.0
    if t < t0 + SLIDE:
        return max(0.0, teacher.ease_out_back((t - t0) / SLIDE))
    if t > t1 - SLIDE:
        u = (t1 - t) / SLIDE
        return u * u
    return 1.0


def state(t: float, plan: list[dict], vis: str = "rest") -> dict | None:
    """Marie's pose / mouth / slide at time t, or None. plan items: {"kind": "pop"|"tag", "t0", "t1", "say"?}."""
    from production import choreo
    for c in plan:
        k = slide(t, c["t0"], c["t1"])
        if k <= 0:
            continue
        if c["kind"] == "pop":
            pose = POP_POSES[0] if t < c["t0"] + (c["t1"] - c["t0"]) * 0.45 else POP_POSES[1]
            return {"pose": pose, "vis": "rest", "slide": k, "age": t - c["t0"]}
        talking = c["say_t0"] <= t <= c["say_t1"]
        j = int(max(0.0, t - c["say_t0"]) / CADENCE)
        pose = choreo.marie_line({"say": c["say"]}, j) if talking else ("laugh" if t > c["say_t1"] else "wink_thumb")
        return {"pose": pose, "vis": vis if talking else "rest", "slide": k, "age": t - c["t0"]}
    return None


def prof_reacts(t: float, plan: list[dict]) -> str | None:
    """His pose while her tag is said: caught off guard first, then he laughs (choreo.listener)."""
    from production import choreo
    for c in plan:
        if c["kind"] == "tag" and c["say_t0"] <= t <= c["t1"]:
            k = int((t - c["say_t0"]) / 0.9)
            return choreo.listener("prof", {"say": c["say"], "act": "tag"}, k)
    return None


def draw(im, st: dict, frame_h: int, t: float) -> None:
    """Marie waist-up on the right, at the prof's scale, feet on his foot line, facing him; slides in from the right edge."""
    from production import duo, profpose, stage as G, teacher
    pose = duo.marie_pose(st["pose"])
    scale = 1 + 0.012 * math.sin(2 * math.pi * t / 2.3)
    h = teacher.V2_H * scale
    hq = int(round(1000 * h / G.REF_SCREEN_H / 8)) * 8
    sp, sh = duo._sprite(pose, st["vis"], True, hq)                  # mirrored: she faces left, toward him
    k = hq / 1000.0 * G.k_ref()
    fx, fy = duo._meta(pose)["foot"]
    fxs = sp.width - fx * k
    ih = profpose.info("idle")["size"][1]
    ify = profpose.info("idle")["foot"][1]
    kp = h / ih
    foot_y = frame_h - int(h * teacher.V2_SHOW) + ify * kp
    cx = CX + (1 - st["slide"]) * 520                               # off the right edge when slide = 0
    x, y = int(round(cx - fxs)), int(round(foot_y - fy * k))
    im.paste(sh, (x + 4, y + 10), sh)
    im.paste(sp, (x, y), sp)
