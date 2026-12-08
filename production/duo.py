"""Duo bits for the long-form: Dr. Marie Curie-ous drops into Prof Brainstein's class (scene type "duo").

The teaching stays serious; a duo scene is a short, family-friendly interlude between parts of the lesson (the human, 2026-12-06):
  call      - his phone rings, she calls from the restaurant ("I am at the restaurant waiting for you"); she shows in a phone bubble
  visit     - she walks in (with drinks), they talk, she walks out
  cameo     - she walks in, says one thing, walks out
  takeover  - she walks in, gives him a playful nudge off the stage, explains a part herself; he comes back and she runs off
  duo_outro - she walks in and they say the conclusion together, then laugh

Script: {"type": "duo", "bit": "call", "lines": [{"who": "marie" | "prof" | "both", "say": ..., "via": "phone"?, "pose": <catalog id>?}]}
Only the speaker's mouth moves ("both" = both mouths, both voices mixed). Poses are catalog ids (config/pose_catalog.json) resolved
through their fallback chains, so a missing drawing never breaks a build. Marie is drawn from assets/rig/marie (production/rig.py);
the prof keeps his own rig (production/stage.py), so videos without duo scenes are unchanged.
Video builders read only the library; this module never makes assets."""
from __future__ import annotations

import json
import math
from functools import lru_cache

BITS = ("call", "visit", "cameo", "takeover", "duo_outro")
WHO = ("prof", "marie", "both")
LEAD = {"call": 1.7, "visit": 1.6, "cameo": 1.6, "takeover": 2.6, "duo_outro": 1.5}   # s of action before the first line
TAIL = {"call": 0.7, "visit": 1.6, "cameo": 1.6, "takeover": 2.0, "duo_outro": 2.0}   # s of action after the last line
MAX_SCENES = 4
MAX_SPOKEN = 20.0                     # s of speech in one duo scene
MAX_SHARE = 0.10                      # of the runtime
MAX_LINES = 6
SPOT = {"L": 830, "R": 1090}          # Marie's feet x when the prof stands on L / R (a conversation distance apart)
EDGE = {"L": -230, "R": 2150}         # off-screen x on each side
PHONE_BAND = (300.0, 3400.0)          # telephone voice band, Hz
BUBBLE = (0, 360, 175)                # phone bubble (x offset from her spot, centre y, radius)
FPS = 30


# ---------------------------------------------------------------- voices
def who(l: dict) -> str:
    return l.get("who") or "prof"


def vkey(l: dict) -> str:
    """Key of a line in the builder's `voiced` dict. Prof lines keep their text as key (old builds unchanged)."""
    w = who(l)
    k = l["say"] if w == "prof" else f"{w}|{l['say']}"
    k = k + "|phone" if l.get("via") == "phone" else k
    return k + f"|pace{l['pace']:g}" if l.get("pace") else k        # a faster take (style-2 CTA); absent = the old key


def voice_parts(l: dict) -> list[dict]:
    """The single-speaker takes a line needs ("both" = the prof's take and Marie's take)."""
    base = {k: v for k, v in l.items() if k != "via"}
    if who(l) == "both":
        return [dict(base, who="prof"), dict(base, who="marie")]
    return [base]


def phone(data, sr: int):
    """Telephone sound: keep 300-3400 Hz (soft edges), a touch of level."""
    import numpy as np
    n = len(data)
    spec = np.fft.rfft(data)
    f = np.fft.rfftfreq(n, 1 / sr)
    lo, hi = PHONE_BAND
    g = np.clip((f - lo * 0.8) / (lo * 0.4), 0, 1) * np.clip((hi * 1.15 - f) / (hi * 0.3), 0, 1)
    y = np.fft.irfft(spec * g, n).astype("float32")
    peak = float(np.abs(y).max()) or 1.0
    return (y * min(2.0, 0.9 * float(np.abs(data).max() or 1.0) / peak)).astype("float32")


def finish_voices(scenes: list[dict], out: dict) -> dict:
    """Add the derived takes: "both|..." (the two voices together) and "...|phone" (band-limited)."""
    import numpy as np
    from commentary import expressive
    for s in scenes:
        for l in s.get("lines", []):
            k = vkey(l)
            if k in out:
                continue
            plain = {kk: vv for kk, vv in l.items() if kk not in ("via", "pace")}
            if who(l) == "both":
                a, b = (out[expressive.voice_key(p)] for p in voice_parts(l))
                xa, xb = a["data"], _resample(b["data"], b["sr"], a["sr"])
                n = max(len(xa), len(xb))
                mix = 0.62 * np.pad(xa, (0, n - len(xa))) + 0.62 * np.pad(xb, (0, n - len(xb)))
                base = {"wav": f"{a.get('wav')}+{b.get('wav')}", "dur": n / a["sr"], "data": mix.astype("float32"), "sr": a["sr"],
                        "engine": a.get("engine", "kokoro"), "derived": True}
                out[vkey(plain)] = base
            src = out[vkey(plain)]
            if l.get("via") == "phone":
                src = dict(src, data=phone(src["data"], src["sr"]), wav=f"{src.get('wav')}|phone", derived=True)
                out[vkey({**plain, "via": "phone"})] = src
            if l.get("pace"):
                data = tempo(src["data"], src["sr"], float(l["pace"]))
                src = dict(src, data=data, dur=len(data) / src["sr"], wav=f"{src.get('wav')}|pace{l['pace']:g}", derived=True)
            out[k] = src
    return out


def tempo(data, sr: int, speed: float):
    """Faster (speed > 1) without raising the pitch: ffmpeg atempo."""
    import subprocess
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-", "-af", f"atempo={speed:.4f}",
                        "-f", "f32le", "-ar", str(sr), "-ac", "1", "-"], input=np.asarray(data, "float32").tobytes(), capture_output=True,
                       check=True)
    return np.frombuffer(r.stdout, dtype="float32").copy()


def _resample(x, sr: int, to: int):
    import numpy as np
    if sr == to:
        return x
    return np.interp(np.linspace(0, len(x) - 1, int(len(x) * to / sr)), np.arange(len(x)), x).astype("float32")


# ---------------------------------------------------------------- script rules
def validate(scenes: list[dict], est_sec, scene_est) -> list[str]:
    """Duo rules: catalog poses only, the right speakers, short and rare (the lesson stays the show)."""
    from production.assets import catalog
    bad = []
    duo = [i for i, s in enumerate(scenes) if s.get("type") == "duo"]
    total = sum(scene_est(s) for s in scenes) or 1.0
    for i, s in enumerate(scenes):
        where = f"scene {i + 1} ({s.get('type')})"
        lines = s.get("lines", [])
        if s.get("type") != "duo":
            if any(who(l) != "prof" or l.get("via") for l in lines):
                bad.append(f"{where}: only duo scenes have other speakers or a phone voice")
            continue
        bit = s.get("bit")
        if bit not in BITS:
            bad.append(f"{where}: bit must be one of {', '.join(BITS)}"); continue
        if i == 0:
            bad.append(f"{where}: open with the lesson, not a duo bit")
        if i > 0 and scenes[i - 1].get("type") == "duo":
            bad.append(f"{where}: two duo scenes in a row")
        if not 1 <= len(lines) <= MAX_LINES:
            bad.append(f"{where}: 1-{MAX_LINES} lines")
        spoken = sum(est_sec(l.get("say", "")) for l in lines)
        if spoken > MAX_SPOKEN:
            bad.append(f"{where}: about {spoken:.0f} s of speech, max {MAX_SPOKEN:.0f}")
        for j, l in enumerate(lines):
            w = who(l)
            if w not in WHO:
                bad.append(f"{where} line {j + 1}: who must be prof, marie or both")
                continue
            if l.get("via") not in (None, "phone"):
                bad.append(f"{where} line {j + 1}: via can only be 'phone'")
            if l.get("via") == "phone" and (bit != "call" or w != "marie"):
                bad.append(f"{where} line {j + 1}: only Marie speaks over the phone, in a call")
            if bit == "call" and w == "marie" and l.get("via") != "phone":
                bad.append(f"{where} line {j + 1}: in a call Marie speaks via phone")
            if bit == "call" and w == "both":
                bad.append(f"{where} line {j + 1}: no 'both' lines over the phone")
            if l.get("pose"):
                for c in (("prof", "marie") if w == "both" else (w,)):
                    bad += [f"{where} line {j + 1}: {p}" for p in catalog.check_ids(c, [l["pose"]])]
        if bit == "call" and not any(who(l) == "marie" for l in lines):
            bad.append(f"{where}: a call needs Marie on the line")
        if bit == "duo_outro" and not any(who(l) == "both" for l in lines):
            bad.append(f"{where}: the duo outro ends with a line said together (who: both)")
        if bit == "duo_outro" and i < len(scenes) - 3:
            bad.append(f"{where}: the duo outro belongs at the end")
    if len(duo) > MAX_SCENES:
        bad.append(f"{len(duo)} duo scenes, max {MAX_SCENES}")
    share = sum(scene_est(scenes[i]) for i in duo) / total
    if share > MAX_SHARE:
        bad.append(f"duo scenes take about {share:.0%} of the video, max {MAX_SHARE:.0%}")
    return bad


def extra_sec(s: dict) -> float:
    return LEAD.get(s.get("bit"), 0.0) + TAIL.get(s.get("bit"), 0.0) if s.get("type") == "duo" else 0.0


# ---------------------------------------------------------------- poses
@lru_cache(maxsize=256)
def prof_pose(pid: str) -> str:
    """A catalog id -> the nearest pose the prof's stage rig can draw (walks the catalog fallback chain)."""
    from production import teacher2 as T2
    from production.assets import catalog
    have = T2.rig()["poses"]
    items = catalog.items("prof")
    cur = pid
    while cur and cur not in have:
        cur = items.get(cur, {}).get("fallback")
    return cur or "idle"


@lru_cache(maxsize=256)
def marie_pose(pid: str) -> str:
    from production.assets import catalog
    try:
        return catalog.resolve("marie", pid)[0]
    except (KeyError, FileNotFoundError, ValueError):
        return "idle"


# drawn facing: Marie's sheet faces right, except run1 (faces left)
FACES_LEFT = {"run1"}


def _mirror_for(pose: str, face_left: bool) -> bool:
    return face_left != (pose in FACES_LEFT)


# ---------------------------------------------------------------- per-frame track
def _mouth(v: dict, sp: list, nfr_line: int, cu=None):
    from production import teacher, visemes
    lv = teacher.levels(v["data"], v["sr"], nfr_line, FPS)
    vv = visemes.frames(sp, lv, FPS, segs=cu) if (sp or cu) else visemes.from_loudness(lv)
    return vv, lv


def _lerp(a: float, b: float, u: float) -> float:
    from production.stage import ease
    return a + (b - a) * ease(min(1.0, max(0.0, u)))


def track(scenes: list[dict], voiced: dict, spans: dict, nfr: int, tk: dict, cues: dict | None = None) -> dict:
    """Fill the prof's arrays for the duo scenes and add Marie's (m_*), the phone bubble and the sound effects. Frames outside duo
    scenes are not touched."""
    from production import stage as G
    m = {k: [None] * nfr for k in ("m_pose", "m_cx", "m_mirror", "m_walk", "m_age")}
    m["m_vis"] = ["rest"] * nfr
    m["m_lvl"] = [0.0] * nfr
    m["bubble"] = [0.0] * nfr
    sfx = []
    walk_mirror = {"R": False, "L": True}
    for si, s in enumerate(scenes):
        if s.get("type") != "duo":
            continue
        f0 = int(round(s["start"] * FPS))
        f1 = min(nfr, int(round(scenes[si + 1]["start"] * FPS))) if si + 1 < len(scenes) else nfr
        if f1 <= f0:
            continue
        side = "L" if tk["side_mix"][f0] < 0.5 else "R"
        home, spot = G.SIDE_CX[side], SPOT[side]
        far = "R" if side == "L" else "L"
        m_edge, p_edge = EDGE[far], EDGE[side]
        face_prof = side == "L"                            # Marie stands right of a prof on L, so she faces left
        lines = s["lines"]
        s0, l0, l1, s1 = s["start"], lines[0]["start"], lines[-1]["end"], s["end"]
        bit = s["bit"]
        # mouths: only the speaker's
        p_vis, m_vis = {}, {}
        for l in lines:
            v = voiced[vkey(l)]
            n = int(v["dur"] * FPS)
            vv, lv = _mouth(v, spans.get(vkey(l)) or [], n, (cues or {}).get(vkey(l)))
            b = int(round(l["start"] * FPS))
            for k in range(n):
                if who(l) in ("prof", "both"):
                    p_vis[b + k] = (vv[k], float(lv[k]))
                if who(l) in ("marie", "both"):
                    m_vis[b + k] = (vv[k], float(lv[k]))

        def line_at(t):
            cur = None
            for l in lines:
                if t >= l["start"] - 0.12:
                    cur = l
            return cur

        def talk_pose(l, t, c):
            if l.get("pose"):
                return l["pose"]
            cyc = {"prof": ["explain", "idle", "explain2"], "marie": ["explain", "idle", "point"]}[c]
            return cyc[int(max(0.0, t - l["start"]) / 2.4) % len(cyc)]

        # sound effects
        if bit == "call":
            sfx += [("ring", s0 + 0.1, 0.45), ("ring", s0 + 0.85, 0.45), ("click", s0 + 1.45, 0.5)]
        if bit in ("visit", "cameo", "takeover", "duo_outro"):
            tk["steps"] += [s0 + 0.1, s0 + 0.9]
        if bit in ("visit", "cameo"):
            tk["steps"] += [l1 + 0.3, l1 + 1.1]
        if bit == "takeover":
            sfx.append(("bump", s0 + 1.45, 0.55))
            tk["steps"] += [l1 + 0.3, l1 + 0.8]
        last_p, last_pt, last_m, last_mt = None, s0, None, s0
        for f in range(f0, f1):
            t = f / FPS
            cur = line_at(t)
            spk = who(cur) if cur and t < cur["end"] + 0.3 else None
            # ---------------- the prof
            p_pose, p_cx, p_walk, p_mirror = "idle", home, -1.0, side == "R"
            if bit == "call":
                p_pose = "phone_ear" if t >= s0 + 1.35 else "idle"
                if spk in ("prof",) and cur.get("pose"):
                    p_pose = cur["pose"]
            elif bit == "takeover":
                if t < s0 + 1.45:
                    p_pose = "idle"
                elif t < s0 + 2.35:                         # nudged: a stumble, then he hurries off his side
                    u = (t - s0 - 1.45) / 0.9
                    p_pose = "stumble" if u < 0.3 else ("walk1", "walk2", "walk3", "walk2")[int((t - s0) * 12) % 4]
                    p_cx = _lerp(home, p_edge, (u - 0.2) / 0.8)
                    p_walk = u
                    p_mirror = walk_mirror["L" if p_edge < home else "R"] if u >= 0.3 else p_mirror
                elif t < l1 + 0.45:
                    p_pose = None                           # off stage while she teaches
                elif t < l1 + 1.45:                          # back in, a little out of breath
                    u = (t - l1 - 0.45) / 1.0
                    p_pose = ("walk1", "walk2", "walk3", "walk2")[int(t * 12) % 4]
                    p_cx = _lerp(p_edge, home, u)
                    p_walk = u
                    p_mirror = walk_mirror["R" if home > p_edge else "L"]
                else:
                    p_pose = "explain"
            elif bit == "duo_outro" and t > l1 + 0.1:
                p_pose = "laugh"
            if p_pose and p_walk < 0 and spk in ("prof", "both") and not (bit == "call" and not cur.get("pose")):
                p_pose = talk_pose(cur, t, "prof")
            elif p_pose and p_walk < 0 and spk == "marie" and bit != "call":
                p_pose = "idle"
            if p_pose:
                p_pose = prof_pose(p_pose)
            if p_pose != last_p:
                last_p, last_pt = p_pose, t
            tk["t_pose"][f], tk["t_cx"][f], tk["t_mirror"][f], tk["t_walk"][f] = p_pose, p_cx, p_mirror, p_walk
            tk["t_aim"][f] = tk["t_aim_t0"][f] = tk["ring"][f] = tk["ring_t0"][f] = None
            tk["pose_t0"][f] = last_pt
            tk["vis"][f], tk["lvl"][f] = p_vis.get(f, ("rest", 0.0))
            # ---------------- Marie
            mp, mcx, mwalk, mface = None, spot, -1.0, face_prof
            if bit == "call":
                if s0 + 1.45 <= t <= l1 + 0.55:
                    k = min(1.0, (t - s0 - 1.45) / 0.25, max(0.0, (l1 + 0.55 - t) / 0.25))
                    m["bubble"][f] = round(G.out_back(k) if k < 1 else 1.0, 3)
                    mp = "phone_ear"
                    mcx = spot
            else:
                enter_end = s0 + (1.4 if bit != "takeover" else 1.4)
                stand = home if bit == "takeover" else spot
                if t < s0 + 0.1:
                    mp = None
                elif t < enter_end:                          # walks in from the far side
                    u = (t - s0 - 0.1) / (enter_end - s0 - 0.1)
                    target = (home + (260 if side == "L" else -260)) if bit == "takeover" else spot
                    mcx = _lerp(m_edge, target, u)
                    mp = ("walk1", "walk2")[int(t * 7) % 2]
                    mwalk = u
                    mface = m_edge > target                  # walking left = facing left
                elif bit == "takeover" and t < s0 + 2.4:     # the nudge, then she steps into his place
                    mp = "hip_bump" if t < s0 + 1.9 else ("walk1", "walk2")[int(t * 7) % 2]
                    tgt = home + (260 if side == "L" else -260)
                    mcx = tgt if t < s0 + 1.9 else _lerp(tgt, home, (t - s0 - 1.9) / 0.5)
                    mface = side == "L" if t < s0 + 1.9 else (home < tgt)
                elif bit == "takeover" and t >= l1 + 0.15:   # he is back: she runs off
                    u = (t - l1 - 0.15) / 1.1
                    if u < 1:
                        mp, mcx, mwalk = "run1", _lerp(home, m_edge, u), u
                        mface = m_edge < home
                elif bit in ("visit", "cameo") and t >= l1 + 0.3:   # walks back out
                    u = (t - l1 - 0.3) / 1.2
                    if u < 1:
                        mp, mcx, mwalk = ("walk1", "walk2")[int(t * 7) % 2], _lerp(spot, m_edge, u), u
                        mface = m_edge < spot
                else:
                    mcx = stand
                    mface = face_prof if bit != "takeover" else side == "R"   # teaching from his spot she faces the board
                    if bit == "duo_outro" and t > l1 + 0.1:
                        mp = "laugh"
                    elif spk in ("marie", "both"):
                        mp = talk_pose(cur, t, "marie")
                    else:
                        mp = "drink_hold" if bit == "visit" else "idle"
            if mp:
                mp = marie_pose(mp)
                m["m_pose"][f], m["m_cx"][f], m["m_walk"][f] = mp, mcx, mwalk
                m["m_mirror"][f] = _mirror_for(mp, mface)
                if mp != last_m:
                    last_m, last_mt = mp, t
                m["m_age"][f] = last_mt
                m["m_vis"][f], m["m_lvl"][f] = m_vis.get(f, ("rest", 0.0))
    tk.update(m)
    tk["sfx"] = sfx
    return tk


# ---------------------------------------------------------------- drawing
@lru_cache(maxsize=1)
def _k_ref() -> float:
    from production import stage as G
    return G.k_ref()


@lru_cache(maxsize=64)
def _meta(pose: str) -> dict:
    from production.assets import catalog
    return json.loads(catalog.path("marie", pose).with_suffix(".json").read_text(encoding="utf-8"))


@lru_cache(maxsize=160)
def _face(pose: str, vis: str, blink: float = 0.0):
    from production import eyes, rig
    im = rig.compose("marie", pose, vis)
    lid = eyes.lid("marie", pose, blink) if blink > 0.02 else None
    if lid is not None:
        im = im.copy()
        im.alpha_composite(lid)
    return im


@lru_cache(maxsize=400)
def _sprite(pose: str, vis: str, mirror: bool, hq: int, blink: float = 0.0):
    from PIL import Image, ImageFilter
    im = _face(pose, vis, blink)
    k = hq / 1000.0 * _k_ref()
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    if mirror:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sh.putalpha(im.getchannel("A").point(lambda v: int(v * 0.35)).filter(ImageFilter.GaussianBlur(9)))
    return im, sh


def draw_marie(im, pose: str, vis: str, mirror: bool, cx: float, t_vis: float, age: float, lvl: float, walk: float,
               blink: float = 0.0, nod: float = 0.0) -> None:
    from production import stage as G
    s, dy = G.motion(t_vis, age, lvl, pose, walk)
    dy += nod
    hq = int(round(1000 * s / 8)) * 8
    sp, sh = _sprite(pose, vis, mirror, hq, blink)
    k = hq / 1000.0 * _k_ref()
    fx, fy = _meta(pose)["foot"]
    fxs = fx * k if not mirror else sp.width - fx * k
    x, y = int(round(cx - fxs)), int(round(G.FOOT_Y + dy - fy * k))
    im.paste(sh, (x + 5, y + 10), sh)
    im.paste(sp, (x, y), sp)


@lru_cache(maxsize=24)
def _bubble_face(vis: str, r: int):
    """Head and shoulders of Marie on the phone, in a round frame of radius r."""
    from PIL import Image, ImageDraw
    from production import rig
    pose = marie_pose("phone_ear")
    full = _face(pose, vis)
    ent = rig.rig("marie")["poses"].get(pose) or {}
    mx0, my0, mx1, my1 = ent.get("mouth") or (int(full.width * 0.45), int(full.height * 0.3), int(full.width * 0.7), int(full.height * 0.34))
    cx, cy = (mx0 + mx1) / 2, (my0 + my1) / 2 - (mx1 - mx0) * 0.9
    half = (mx1 - mx0) * 2.6
    crop = full.crop((int(cx - half), int(cy - half), int(cx + half), int(cy + half)))
    d = 2 * r
    bg = Image.new("RGBA", crop.size, (236, 228, 205, 255))
    bg.alpha_composite(crop)
    face = bg.resize((d, d), Image.LANCZOS)
    mask = Image.new("L", (d * 4, d * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, d * 4 - 1, d * 4 - 1), fill=255)
    out = Image.new("RGBA", (d + 24, d + 24), (0, 0, 0, 0))
    ring = Image.new("L", ((d + 24) * 4, (d + 24) * 4), 0)
    ImageDraw.Draw(ring).ellipse((0, 0, (d + 24) * 4 - 1, (d + 24) * 4 - 1), fill=255)
    out.paste((255, 214, 64, 255), (0, 0), ring.resize((d + 24, d + 24), Image.LANCZOS))
    out.paste(face, (12, 12), mask.resize((d, d), Image.LANCZOS))
    return out


def draw_bubble(im, k: float, vis: str, cx: float) -> None:
    from PIL import Image
    if k <= 0.02:
        return
    dx, cy, r = BUBBLE
    b = _bubble_face(vis, r)
    if k != 1.0:
        b = b.resize((max(1, int(b.width * k)), max(1, int(b.height * k))), Image.BILINEAR)
    im.paste(b, (int(cx + dx - b.width / 2), int(cy - b.height / 2)), b)
    if k > 0.9:
        from production import niche_a2_long as L
        lay = L.text_layer("Dr. Marie Curie-ous", L.F_CHALK, 38, L.CHALK, 600)
        im.paste(lay, (int(cx + dx - lay.width / 2), int(cy + r + 26)), lay)


def draw(im, sp: dict, f: int, t: float) -> None:
    """Render-worker hook: Marie on stage, or her phone bubble, at frame f."""
    if sp["bubble"][f]:
        draw_bubble(im, sp["bubble"][f], sp["m_vis"][f], sp["m_cx"][f])
        return
    pose = sp["m_pose"][f]
    if pose:
        draw_marie(im, pose, sp["m_vis"][f], sp["m_mirror"][f], sp["m_cx"][f], 9.0 + t, t - sp["m_age"][f], sp["m_lvl"][f],
                   sp["m_walk"][f], sp["m_blink"][f] if sp.get("m_blink") else 0.0, sp["m_nod"][f] if sp.get("m_nod") else 0.0)


# ---------------------------------------------------------------- sound effects
def sfx(name: str, sr: int):
    import numpy as np
    if name == "ring":                                        # a desk-phone trill: 440 + 480 Hz, warbled at 20 Hz
        t = np.arange(int(0.55 * sr)) / sr
        x = (np.sin(2 * np.pi * 440 * t) + np.sin(2 * np.pi * 480 * t)) * (0.5 + 0.5 * np.sign(np.sin(2 * np.pi * 20 * t)))
        env = np.minimum(1, t / 0.01) * np.minimum(1, (t[-1] - t) / 0.03)
        return (0.22 * x * env).astype("float32")
    if name == "click":                                       # the handset picked up
        t = np.arange(int(0.05 * sr)) / sr
        return (0.5 * np.sin(2 * np.pi * 1900 * t) * np.exp(-t * 160)).astype("float32")
    if name == "bump":                                        # a soft comic bump (the nudge)
        t = np.arange(int(0.28 * sr)) / sr
        f = 190 - 120 * t / t[-1]
        return (0.6 * np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 14)).astype("float32")
    raise KeyError(name)


# ---------------------------------------------------------------- QC
def checks(scenes: list[dict], tk: dict, nfr: int, total: float) -> list[dict]:
    """speaker_mouth: during a line only its speaker's mouth moves; interlude_budget: duo bits stay short and rare."""
    duo = [s for s in scenes if s.get("type") == "duo"]
    if not duo:
        return []
    wrong = 0
    for s in duo:
        for l in s["lines"]:
            for f in range(int((l["start"] + 0.1) * FPS), min(nfr, int((l["end"] - 0.1) * FPS))):
                if who(l) == "marie" and tk["vis"][f] != "rest":
                    wrong += 1
                if who(l) == "prof" and tk["m_vis"][f] != "rest":
                    wrong += 1
    secs = sum(s["end"] - s["start"] for s in duo)
    over = len(duo) > MAX_SCENES or secs / max(total, 1.0) > MAX_SHARE
    return [{"check": "speaker_mouth", "severity": "fail" if wrong else "ok",
             "detail": f"{wrong} frames where the listener's mouth moved"},
            {"check": "interlude_budget", "severity": "fail" if over else "ok",
             "detail": f"{len(duo)} duo scene(s), {secs:.0f} s = {secs / max(total, 1.0):.1%} of the video (max {MAX_SCENES}, {MAX_SHARE:.0%})"}]
