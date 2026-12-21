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
import re
from functools import lru_cache

BITS = ("call", "visit", "cameo", "takeover", "duo_outro")
WHO = ("prof", "marie", "both")
LEAD = {"call": 2.4, "visit": 2.1, "cameo": 1.2, "takeover": 3.1, "duo_outro": 1.5}   # s of action before the first line
TAIL = {"call": 0.7, "visit": 1.6, "cameo": 1.6, "takeover": 2.0, "duo_outro": 2.0}   # s of action after the last line
# no music (2026-12-19): the silent laugh-bow-wave after the last duo line was 2.6 s of dead air (manipulation-persuasion, 2026-12-20)
OUTRO_TAIL_QUIET = 0.8                 # 1.0 still left 1.62 s of quiet (QC dead air, 2026-12-20)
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
        if s.get("phone") not in (None, "mobile", "desk") or (s.get("phone") and s["bit"] != "call"):
            bad.append(f"{where}: phone is 'mobile' or 'desk', in a call only")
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
    return lead(s) + tail(s) if s.get("type") == "duo" else 0.0


# ---------------------------------------------------------------- poses
@lru_cache(maxsize=256)
def prof_pose(pid: str) -> str:
    """A catalog id -> the nearest pose the prof's stage rig can draw (walks the catalog fallback chain)."""
    from production import profpose
    from production.assets import catalog
    have = set(profpose.names())                       # all 81 drawable prof poses, not only the 17 teacher2 sprites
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


GIVE = re.compile(r"\bhere(,| is| you go)?[^.!?]{0,20}\bwater\b", re.I)   # "Here, water." -> she hands him a glass
RING_AT = (0.15, 0.95, 1.75)               # call: three rings before he answers (the caller stays unknown)
ANSWER = 2.05                              # call: he answers here (click)
WATER_TAIL = 2.6                           # visit with water: he sips after the last line


def give_word_time(l: dict, spans: dict) -> float | None:
    """Time (s, from the line's start) of the word 'water' in a line that hands him a glass, or None."""
    if who(l) != "marie" or not (l.get("give") == "water" or GIVE.search(l.get("say", ""))):
        return None
    for w, a, b in spans.get(vkey(l)) or []:
        if re.sub(r"[^a-z]", "", w.lower()) == "water":
            return float(b)
    m = GIVE.search(l["say"])
    return (m.end() / max(1, len(l["say"]))) * 0.9 if m else None


def _quiet() -> bool:
    from config import settings as S
    return bool(getattr(S, "NO_MUSIC", False))


def lead(s: dict) -> float:
    return LEAD.get(s.get("bit"), 0.0)


def tail(s: dict) -> float:
    if s.get("bit") == "duo_outro" and _quiet():
        return OUTRO_TAIL_QUIET
    if s.get("bit") == "visit" and any(GIVE.search(l.get("say", "")) or l.get("give") for l in s.get("lines", [])):
        return WATER_TAIL
    return TAIL.get(s.get("bit"), 0.0)


def track(scenes: list[dict], voiced: dict, spans: dict, nfr: int, tk: dict, cues: dict | None = None) -> dict:
    """Fill the prof's arrays for the duo scenes and add Marie's (m_*), the phone bubble, props and the sound effects. Frames outside
    duo scenes are not touched. Choreography (the human, 2026-12-08): every entrance has a cue (knock, ring, sneak, pop-in), the caller
    stays anonymous until he recognises her, the listener reacts all the time (production/choreo.py), and 'Here, water' is acted out:
    the glass travels from her hand to his, he holds it while he answers, then sips."""
    from production import choreo
    from production import stage as G
    m = {k: [None] * nfr for k in ("m_pose", "m_cx", "m_mirror", "m_walk", "m_age")}
    m["m_vis"] = ["rest"] * nfr
    m["m_lvl"] = [0.0] * nfr
    m["bubble"] = [0.0] * nfr
    m["reveal"] = [0.0] * nfr                    # call: 0 = unknown caller, 1 = her face (flip in between)
    m["ringing"] = [0.0] * nfr                   # call: the phone screen shaking in his hand
    m["glass"] = [None] * nfr                    # water: ["m"] in her hand, ["fly", u, x0, y0, x1, y1], or None (his sprite has it)
    sfx = []
    walk_mirror = {"R": False, "L": True}
    cad = choreo.CADENCE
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
        s0, l0, l1 = s["start"], lines[0]["start"], lines[-1]["end"]
        bit = s["bit"]
        # takeover: he storms back in as soon as SHE has finished (so his comeback line is said on stage, not off it)
        lm1 = max([l["end"] for l in lines if who(l) in ("marie", "both")] or [l1])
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
        # water: when the glass changes hands
        give_t = None
        for l in lines:
            g = give_word_time(l, spans)
            if g is not None:
                give_t = l["start"] + g
                break
        # call: when the caller is recognised (the prof's first line after her first line, or a line marked reveal)
        reveal_t = None
        if bit == "call":
            heard = False
            for l in lines:
                if l.get("reveal"):
                    reveal_t = l["start"]; break
                if who(l) == "marie":
                    heard = True
                elif heard:
                    reveal_t = l["start"]; break
            reveal_t = reveal_t or l1

        def line_at(t):
            cur = None
            for l in lines:
                if t >= l["start"] - 0.12:
                    cur = l
            return cur

        # sound effects
        if bit == "call":
            sfx += [("ring", s0 + r, 0.45) for r in RING_AT] + [("click", s0 + ANSWER, 0.5), ("click", l1 + 0.35, 0.4)]
        if bit == "visit":
            sfx += [("knock", s0 + 0.08, 0.55), ("knock", s0 + 0.36, 0.5)]
            tk["steps"] += [s0 + 0.6, s0 + 1.3]
        if bit in ("cameo", "duo_outro"):
            tk["steps"] += [s0 + 0.1, s0 + 0.7]
        if bit == "takeover":
            if _quiet():                                             # no music under her sneak: her tiptoes are heard (not dead air)
                tk["steps"] += [s0 + 0.35, s0 + 0.85, s0 + 1.35]
            sfx.append(("bump", s0 + 1.95, 0.55))
            tk["steps"] += [l1 + 0.3, l1 + 0.8]
        if bit in ("visit", "cameo"):
            tk["steps"] += [l1 + 0.3, l1 + 1.1]
        if give_t is not None:
            sfx.append(("whoosh", give_t - 0.05, 0.35))
            sfx.append(("clink", give_t + 0.35, 0.4))
            sfx.append(("gulp", l1 + 0.9, 0.5))
        last_p, last_pt, last_m, last_mt = None, s0, None, s0
        for f in range(f0, f1):
            t = f / FPS
            cur = line_at(t)
            spk = who(cur) if cur and t < cur["end"] + 0.3 else None
            k_in = int(max(0.0, t - (cur["start"] if cur else s0)) / cad)
            j = lines.index(cur) if cur else 0
            has_glass = give_t is not None and t >= give_t + 0.35   # the prof holds the glass from here on
            desk = s.get("phone") == "desk"                 # a call on the red desk phone instead of his mobile
            # ---------------- the prof
            p_pose, p_cx, p_walk, p_mirror = "explain", home, -1.0, side == "R"
            if spk in ("prof", "both"):
                p_pose = choreo.prof_line(cur, s, j)[k_in % len(choreo.prof_line(cur, s, j))]
            elif spk == "marie":
                p_pose = choreo.listener("prof", cur, k_in)
            elif cur is not None:                               # a pause after a line: he reacts to it
                p_pose = choreo.listener("prof", cur, k_in) if who(cur) == "marie" else choreo.prof_react(cur)
            if bit == "call":
                if t < s0 + RING_AT[0]:
                    p_pose = "explain"
                elif t < s0 + 0.6:
                    p_pose = "shock"                            # the first ring startles him mid-sentence
                elif desk:                                      # the red desk phone: picks up, talks, hangs up
                    if t < l1 + 0.35:
                        p_pose = "dphone_3" if t < s0 + ANSWER or not (spk in ("prof", "both") and k_in % 2) else "dphone_4"
                    elif t < l1 + 0.9:
                        p_pose = "dphone_5"
                elif t < s0 + 1.25:
                    p_pose = "mphone_1"                         # pats his jacket, pulls the phone out
                elif t < s0 + ANSWER:
                    p_pose = "mphone_2"                         # looks at the screen: unknown number
                elif t < l1 + 0.35:
                    p_pose = "mphone_4" if spk in ("prof", "both") and k_in % 2 else "mphone_3"
                elif t < l1 + 0.9:
                    p_pose = "mphone_5"                         # puts it away
                if s0 + RING_AT[0] <= t < s0 + ANSWER:
                    m["ringing"][f] = 1.0 if any(0 <= t - (s0 + r) < 0.55 for r in RING_AT) else 0.35
            elif bit == "visit":
                if s0 + 0.15 <= t < s0 + 1.1:
                    p_pose = "listen"                           # the knock: he turns toward the door
                if has_glass:
                    if t < l1 + 0.15:
                        p_pose = "drink_hold" if spk != "prof" else ("drink_hold", "drink_ahh")[k_in % 2]
                    elif t < l1 + 0.55:
                        p_pose = "drink_raise"
                    elif t < l1 + 1.6:
                        p_pose = "drink_sip"
                    elif t < l1 + 2.15:
                        p_pose = "drink_ahh"
                    else:
                        p_pose = "drink_offer"                  # raises the glass to the viewer: cheers
            elif bit == "cameo":
                if s0 + 0.55 <= t < s0 + 1.3:
                    p_pose = "shock"                            # she pops in: caught off guard
            elif bit == "takeover":
                if t < s0 + 1.95:
                    p_pose = ("explain", "steeple", "finger_up")[int((t - s0) / cad) % 3]   # still teaching, unaware
                elif t < s0 + 2.85:                             # nudged: a stumble, then he hurries off his side
                    u = (t - s0 - 1.95) / 0.9
                    p_pose = (("stumble_1", "stumble_2", "stumble_3")[min(2, int(u / 0.1))] if u < 0.3
                              else ("run_2", "run_4")[int((t - s0) * 8) % 2])   # knocked off balance, then hurries off
                    p_cx = _lerp(home, p_edge, (u - 0.2) / 0.8)
                    p_walk = u
                    p_mirror = walk_mirror["L" if p_edge < home else "R"] if u >= 0.3 else p_mirror
                elif t < lm1 + 0.05:
                    p_pose = None                               # off stage while she teaches
                elif t < lm1 + 0.85:                            # storms back in
                    u = (t - lm1 - 0.05) / 0.8
                    p_pose = ("run_2", "run_4")[int(t * 8) % 2]
                    p_cx = _lerp(p_edge, home, u)
                    p_walk = u
                    p_mirror = walk_mirror["R" if home > p_edge else "L"]
                elif spk is None:
                    p_pose = "hands_hips"
            elif bit == "duo_outro" and t > l1 + 0.1:
                kq = tail(s) / TAIL["duo_outro"]                    # a shorter tail (no music) plays the same beats faster
                p_pose = "laugh" if t < l1 + 0.8 * kq else "bow_2" if t < l1 + 1.4 * kq else "wave_big"   # laughs, bows, waves goodbye
            if p_pose:
                p_pose = prof_pose(p_pose)
                if spk in ("prof", "both") and p_walk < 0 and not _talks("prof", p_pose):
                    p_pose = prof_pose("explain")               # never a reaction-only pose while he speaks
            if p_pose != last_p:
                last_p, last_pt = p_pose, t
            tk["t_pose"][f], tk["t_cx"][f], tk["t_mirror"][f], tk["t_walk"][f] = p_pose, p_cx, p_mirror, p_walk
            tk["t_aim"][f] = tk["t_aim_t0"][f] = tk["ring"][f] = tk["ring_t0"][f] = None
            tk["pose_t0"][f] = last_pt
            tk["vis"][f], tk["lvl"][f] = p_vis.get(f, ("rest", 0.0)) if p_pose and _talks("prof", p_pose) else ("rest", 0.0)
            # ---------------- Marie
            mp, mcx, mwalk, mface = None, spot, -1.0, face_prof
            if bit == "call":
                if s0 + ANSWER <= t <= l1 + 0.35:
                    k = min(1.0, (t - s0 - ANSWER) / 0.25, max(0.0, (l1 + 0.35 - t) / 0.25))
                    m["bubble"][f] = round(G.out_back(k) if k < 1 else 1.0, 3)
                    m["reveal"][f] = round(min(1.0, max(0.0, (t - reveal_t) / 0.35)), 3)
                    mp, mcx = "phone_ear", spot
            else:
                if bit == "takeover":
                    enter0, enter1 = s0 + 0.1, s0 + 1.8          # sneaks in on tiptoe behind him
                elif bit == "cameo":
                    enter0, enter1 = s0 + 0.05, s0 + 0.75        # pops in at a run
                elif bit == "visit":
                    enter0, enter1 = s0 + 0.55, s0 + 1.95        # after the knock
                else:
                    enter0, enter1 = s0 + 0.1, s0 + 1.4
                target = (home + (260 if side == "L" else -260)) if bit == "takeover" else spot
                if t < enter0:
                    mp = None
                elif t < enter1:                                 # walks / sneaks / runs in from the far side
                    u = (t - enter0) / (enter1 - enter0)
                    mcx = _lerp(m_edge, target, u)
                    mp = ("sneak" if bit == "takeover" else ("run_1", "run_2")[int(t * 9) % 2] if bit == "cameo"
                          else ("walk1", "walk2")[int(t * 7) % 2])
                    mwalk = u
                    mface = m_edge > target                      # walking left = facing left
                elif bit == "takeover" and t < s0 + 2.85:        # the nudge, then she steps into his place
                    mp = "bump_ready" if t < s0 + 1.95 else "bump" if t < s0 + 2.35 else ("walk1", "walk2")[int(t * 7) % 2]
                    mcx = target if t < s0 + 2.35 else _lerp(target, home, (t - s0 - 2.35) / 0.5)
                    mface = side == "L" if t < s0 + 2.35 else (home < target)
                elif bit == "takeover" and t >= lm1 + 0.05:      # he is back: she runs off, giggling
                    u = (t - lm1 - 0.05) / 1.1
                    if u < 1:
                        mp, mcx, mwalk = "run1", _lerp(home, m_edge, u), u
                        mface = m_edge < home
                elif bit in ("visit", "cameo") and t >= l1 + (0.3 if give_t is None else 1.0):   # walks back out
                    u = (t - l1 - (0.3 if give_t is None else 1.0)) / 1.2
                    if u < 1:
                        mp, mcx, mwalk = ("walk1", "walk2")[int(t * 7) % 2], _lerp(spot, m_edge, u), u
                        mface = m_edge < spot
                else:
                    mcx = home if bit == "takeover" else spot
                    mface = face_prof if bit != "takeover" else side == "R"   # teaching from his spot she faces the board
                    if bit == "duo_outro" and t > l1 + 0.1:
                        mp = "laugh"
                    elif spk in ("marie", "both"):
                        mp = choreo.marie_line(cur, k_in)
                    elif spk == "prof" or cur is not None:
                        mp = choreo.listener("marie", cur, k_in) if cur else "idle"
                    else:
                        mp = "hands_hips" if bit == "visit" else "idle"   # waiting for him to notice her
                if give_t is not None and mp and t < give_t + 0.1 and mwalk < 0:
                    mp = "explain"                               # holding the glass out on her palm until she hands it over
                if give_t is not None and mp and t < give_t:
                    m["glass"][f] = ["m"]
            if give_t is not None and give_t <= t < give_t + 0.35:
                m["glass"][f] = ["fly", round((t - give_t) / 0.35, 3)]
            if mp:
                mp = marie_pose(mp)
                if spk in ("marie", "both") and mwalk < 0 and not _talks("marie", mp) and bit != "call":
                    mp = marie_pose("explain")
                m["m_pose"][f], m["m_cx"][f], m["m_walk"][f] = mp, mcx, mwalk
                m["m_mirror"][f] = _mirror_for(mp, mface)
                if mp != last_m:
                    last_m, last_mt = mp, t
                m["m_age"][f] = last_mt
                m["m_vis"][f], m["m_lvl"][f] = m_vis.get(f, ("rest", 0.0)) if _talks("marie", mp) or bit == "call" else ("rest", 0.0)
    tk.update(m)
    tk["sfx"] = sfx
    return tk


def _talks(char: str, pose: str) -> bool:
    if char == "prof":
        from production import profpose
        return profpose.talks(pose)
    from production import rig
    return bool((rig.rig("marie")["poses"].get(pose) or {}).get("mouth"))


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
               blink: float = 0.0, nod: float = 0.0, glass: bool = False) -> None:
    from PIL import Image, ImageDraw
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
    if glass and pose in GLASS_AT:                                # the glass she carries (her hand drawn again over it in a fist)
        gx, gy, grip = GLASS_AT[pose]
        hx = x + (gx * k if not mirror else sp.width - gx * k)
        hy = y + gy * k
        h = GLASS_H * k
        draw_glass(im, hx, hy - h / 2 if grip == "palm" else hy - h * 0.22, k)
        if grip == "fist":
            r = int(34 * k)
            box = (int(hx - r), int(hy - r), int(hx + r), int(hy + r))
            m = Image.new("L", (2 * r, 2 * r), 0)
            ImageDraw.Draw(m).ellipse((0, 0, 2 * r - 1, 2 * r - 1), fill=255)
            hand = sp.crop((box[0] - x, box[1] - y, box[2] - x, box[3] - y))
            mask = Image.composite(hand.getchannel("A"), Image.new("L", hand.size, 0), m.resize(hand.size))
            im.paste(hand, box[:2], mask)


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


# where a carried glass sits in Marie's stills (her pixels; read from a 50 px gridded crop, 2026-12-08): (x, y, grip)
# fist = held in the walking hand (the hand is drawn again over the glass), palm = standing on her open palm
GLASS_AT = {"walk1": (365, 505, "fist"), "walk2": (368, 498, "fist"), "explain": (370, 374, "palm")}
GLASS_H = 112                       # glass height in sprite pixels (the prof's drink_hold glass is about this tall)
PROF_GLASS = {"drink_hold": (202, 478)}   # where the glass is in his drink_hold drawing (centre)


@lru_cache(maxsize=8)
def glass_sprite(h: int):
    """A tumbler of water drawn in the sheets' style: ink outline, pale glass, blue water, a white shine."""
    from PIL import Image, ImageDraw
    S = 4
    w = int(h * 0.62)
    im = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ink = (46, 33, 28, 255)
    lw = max(2, int(h * 0.035)) * S
    top, bot = (lw, w * S - lw), (int(w * S * 0.12), int(w * S * 0.88))
    body = [(top[0], lw), (top[1], lw), (bot[1], h * S - lw), (bot[0], h * S - lw)]
    d.polygon(body, fill=(228, 240, 248, 150))
    wl = int(h * S * 0.30)                                         # water line
    fx = lambda y: (top[0] + (bot[0] - top[0]) * y / (h * S), top[1] + (bot[1] - top[1]) * y / (h * S))
    a0, a1 = fx(wl)
    d.polygon([(a0, wl), (a1, wl), (bot[1], h * S - lw), (bot[0], h * S - lw)], fill=(120, 190, 235, 235))
    d.ellipse((a0, wl - h * S * 0.04, a1, wl + h * S * 0.04), fill=(170, 215, 245, 255))
    d.line([(top[0] + w * S * 0.16, h * S * 0.14), (bot[0] + w * S * 0.14, h * S * 0.86)], fill=(255, 255, 255, 210), width=lw)
    d.line(body + [body[0]], fill=ink, width=lw, joint="curve")
    d.ellipse((top[0], lw - h * S * 0.035, top[1], lw + h * S * 0.035), outline=ink, width=lw // 2)
    return im.resize((w, h), Image.LANCZOS)


def _marie_screen(pose: str, mirror: bool, cx: float, px: float, py: float, k: float) -> tuple[float, float]:
    """A point in Marie's pose pixels -> screen, for her standing at cx (no motion scale)."""
    from production import stage as G
    fx, fy = _meta(pose)["foot"]
    w = _meta(pose)["size"][0] if "size" in _meta(pose) else 0
    sx = (px - fx) * k if not mirror else (fx - px) * k
    return cx + sx, G.FOOT_Y - (fy - py) * k


def glass_on_marie(pose: str, mirror: bool, cx: float):
    """(screen x, y of the glass centre, grip, k) when her pose carries it, else None."""
    if pose not in GLASS_AT:
        return None
    k = _k_ref()
    gx, gy, grip = GLASS_AT[pose]
    x, y = _marie_screen(pose, mirror, cx, gx, gy, k)
    h = GLASS_H * k
    return (x, y - h / 2 if grip == "palm" else y - h * 0.22, grip, k)


def glass_on_prof(cx: float, mirror: bool):
    from production import stage as G
    hq, x, y = G.placement("drink_hold", mirror, cx, 1.0, 0.0)
    k = G.k_ref()
    w = G.PP.info("drink_hold")["size"][0] * k
    gx, gy = PROF_GLASS["drink_hold"]
    return (x + (w - gx * k if mirror else gx * k), y + gy * k)


def draw_glass(im, cx: float, cy: float, k: float, tilt: float = 0.0) -> None:
    from PIL import Image
    g = glass_sprite(max(8, int(GLASS_H * k)))
    if tilt:
        g = g.rotate(tilt, resample=Image.BICUBIC, expand=True)
    im.paste(g, (int(cx - g.width / 2), int(cy - g.height / 2)), g)


def draw_bubble(im, k: float, vis: str, cx: float, reveal: float = 1.0, lvl: float = 0.0, t: float = 0.0) -> None:
    """The caller in a round phone bubble. reveal 0 = unknown caller (a dark silhouette, a '?', sound rings that follow her voice),
    then a flip to her face and name once he recognises her (reveal 1)."""
    from PIL import Image, ImageDraw
    from production import niche_a2_long as L
    if k <= 0.02:
        return
    dx, cy, r = BUBBLE
    flip = abs(math.cos(math.pi * reveal)) if 0 < reveal < 1 else 1.0      # 1 -> 0 -> 1 across the flip
    if reveal >= 0.5:
        b = _bubble_face(vis, r)
        name = "Dr. Marie Curie-ous"
    else:
        b = _unknown_face(r)
        name = "Unknown caller"
        if lvl > 0.05:                                                     # her voice, while still unknown: rings pulse out
            ring = Image.new("RGBA", (b.width + 80, b.height + 80), (0, 0, 0, 0))
            dd = ImageDraw.Draw(ring)
            for q in range(2):
                rr = b.width / 2 + 10 + q * 16 + 8 * min(1.0, lvl)
                dd.ellipse((ring.width / 2 - rr, ring.height / 2 - rr, ring.width / 2 + rr, ring.height / 2 + rr),
                           outline=(255, 214, 64, int(170 - q * 70)), width=4)
            ring.alpha_composite(b, (40, 40))
            b = ring
    sx, sy = max(1, int(b.width * k * flip)), max(1, int(b.height * k))
    if (sx, sy) != b.size:
        b = b.resize((sx, sy), Image.BILINEAR)
    im.paste(b, (int(cx + dx - b.width / 2), int(cy - b.height / 2)), b)
    if k > 0.9:
        lay = L.text_layer(name, L.F_CHALK, 38, L.CHALK if reveal >= 0.5 else L.DIM, 600)
        im.paste(lay, (int(cx + dx - lay.width / 2), int(cy + r + 26)), lay)


@lru_cache(maxsize=4)
def _unknown_face(r: int):
    from PIL import Image, ImageDraw
    from production import niche_a2_long as L
    d = 2 * r + 24
    S = 4
    out = Image.new("RGBA", (d * S, d * S), (0, 0, 0, 0))
    dr = ImageDraw.Draw(out)
    dr.ellipse((0, 0, d * S - 1, d * S - 1), fill=(150, 150, 150, 255))
    dr.ellipse((12 * S, 12 * S, (d - 12) * S, (d - 12) * S), fill=(46, 52, 58, 255))
    c = d * S / 2
    dr.ellipse((c - 0.34 * r * S, c - 0.62 * r * S, c + 0.34 * r * S, c + 0.06 * r * S), fill=(22, 24, 28, 255))   # head
    dr.pieslice((c - 0.7 * r * S, c + 0.02 * r * S, c + 0.7 * r * S, c + 1.3 * r * S), 180, 360, fill=(22, 24, 28, 255))  # shoulders
    out = out.resize((d, d), Image.LANCZOS)
    q = L.text_layer("?", L.F_HEAD, int(r * 0.7), (255, 214, 64), 200)
    out.alpha_composite(q, (d // 2 - q.width // 2, int(d * 0.20)))
    return out


def draw_ringing(im, amt: float, pcx: float, mirror: bool, t: float) -> None:
    """His phone screen while it rings: INCOMING CALL / Unknown, shaking on every ring."""
    from PIL import Image, ImageDraw
    from production import niche_a2_long as L
    if amt <= 0:
        return
    w, h = 150, 220
    card = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 22, fill=(24, 26, 30, 255), outline=(240, 240, 240, 255), width=4)
    d.rounded_rectangle((10, 14, w - 11, h - 15), 14, fill=(52, 120, 92, 255))
    for txt, y, size in (("INCOMING", 30, 24), ("CALL", 58, 24), ("Unknown", 120, 26)):
        lay = L.text_layer(txt, L.F_HEAD if size == 24 else L.F_CHALK, size, (255, 255, 255), w - 20)
        card.alpha_composite(lay, (w // 2 - lay.width // 2, y))
    d.ellipse((w // 2 - 22, h - 70, w // 2 + 22, h - 26), fill=(80, 200, 110, 255))
    shake = 6 * math.sin(t * 70) * (1.0 if amt >= 1 else 0.0)
    card = card.rotate(shake, resample=Image.BICUBIC, expand=True)
    x = pcx + (150 if not mirror else -150) - card.width / 2
    im.paste(card, (int(x), 300), card)


def draw(im, sp: dict, f: int, t: float) -> None:
    """Render-worker hook: Marie on stage (with a carried glass), her phone bubble, his ringing phone, a glass in flight."""
    if sp.get("ringing") and sp["ringing"][f]:
        draw_ringing(im, sp["ringing"][f], sp["t_cx"][f], sp["t_mirror"][f], t)
    if sp["bubble"][f]:
        draw_bubble(im, sp["bubble"][f], sp["m_vis"][f], sp["m_cx"][f], sp["reveal"][f] if sp.get("reveal") else 1.0,
                    sp["m_lvl"][f], t)
        return
    pose = sp["m_pose"][f]
    g = sp["glass"][f] if sp.get("glass") else None
    if pose:
        draw_marie(im, pose, sp["m_vis"][f], sp["m_mirror"][f], sp["m_cx"][f], 9.0 + t, t - sp["m_age"][f], sp["m_lvl"][f],
                   sp["m_walk"][f], sp["m_blink"][f] if sp.get("m_blink") else 0.0, sp["m_nod"][f] if sp.get("m_nod") else 0.0,
                   glass=bool(g and g[0] == "m"))
    if g and g[0] == "fly":                                       # from her palm to his hands, on a little arc
        a = glass_on_marie("explain", sp["m_mirror"][f], sp["m_cx"][f]) if sp["m_cx"][f] is not None else None
        b = glass_on_prof(sp["t_cx"][f], sp["t_mirror"][f])
        if a:
            u = g[1]
            e = u * u * (3 - 2 * u)
            x = a[0] + (b[0] - a[0]) * e
            y = a[1] + (b[1] - a[1]) * e - 90 * math.sin(math.pi * u)
            draw_glass(im, x, y, a[3], tilt=-25 * math.sin(math.pi * u) * (1 if b[0] < a[0] else -1))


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
    if name in ("knock", "clink"):                              # door knock, glass clink: the word-matched set (production/sfx_cues.py)
        from production import sfx_cues
        return sfx_cues.sound(name, sr).astype("float32")
    if name == "whoosh":                                       # the glass flying across: band-passed noise sweeping up
        t = np.arange(int(0.32 * sr)) / sr
        rng = np.random.default_rng(7)
        x = rng.standard_normal(len(t))
        f = np.fft.rfftfreq(len(t), 1 / sr)
        x = np.fft.irfft(np.fft.rfft(x) * np.exp(-((f - 1800) / 900) ** 2), len(t))
        env = np.sin(np.pi * t / t[-1]) ** 2
        return (0.5 * x / (np.abs(x).max() or 1) * env).astype("float32")
    if name == "gulp":                                         # a cartoon sip: a short falling blip, twice
        out = []
        for f0 in (420, 330):
            t = np.arange(int(0.09 * sr)) / sr
            ph = 2 * np.pi * np.cumsum(f0 - 900 * t) / sr
            out.append(0.5 * np.sin(ph) * np.exp(-t * 30))
            out.append(np.zeros(int(0.07 * sr)))
        return np.concatenate(out).astype("float32")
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
