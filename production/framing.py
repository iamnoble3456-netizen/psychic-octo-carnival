"""Tighter edits: cut dead time out of a clip window, punch in on the action, change framing at every cut.
Pure helpers (unit-tested) plus one ffmpeg probe. `render.render_segment(..., tight=True)` uses them."""
import subprocess

ZOOMS = [1.0, 1.2, 1.08, 1.35, 1.15]   # framing cycle: every cut changes the crop, so the picture "moves" with the jokes
MIN_PART = 1.0                        # shortest picture part between cuts (s)
BEAT = {"closing": 0.55}              # pause kept before a punchline; other lines run closer together
GAP = 0.24                            # normal pause kept between two lines


def probe_motion(path: str, start: float, dur: float, fps: int = 4) -> dict:
    """{'times': [t...], 'level': [mean abs diff 0..255 ...], 'focus': (cx, cy)} from tiny grayscale frames. Never raises."""
    try:
        import numpy as np
        w, h = 64, 36
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start}", "-t", f"{dur}", "-i", str(path), "-vf",
                            f"fps={fps},scale={w}:{h},format=gray", "-f", "rawvideo", "-"], capture_output=True, timeout=120)
        buf = np.frombuffer(r.stdout, dtype=np.uint8)
        n = len(buf) // (w * h)
        if n < 3:
            return {"times": [], "level": [], "focus": (0.5, 0.5)}
        fr = buf[:n * w * h].reshape(n, h, w).astype(np.int16)
        d = np.abs(np.diff(fr, axis=0))
        level = d.reshape(len(d), -1).mean(axis=1)
        heat = d.mean(axis=0)
        tot = float(heat.sum())
        if tot < 1e-6:
            return {"times": [(i + 1) / fps for i in range(len(level))], "level": [float(x) for x in level], "focus": (0.5, 0.5)}
        ys, xs = np.mgrid[0:h, 0:w]
        cx, cy = float((heat * xs).sum() / tot) / w, float((heat * ys).sum() / tot) / h
        return {"times": [(i + 1) / fps for i in range(len(level))], "level": [float(x) for x in level],
                "focus": (round(0.4 * 0.5 + 0.6 * min(max(cx, 0.15), 0.85), 3), round(0.4 * 0.5 + 0.6 * min(max(cy, 0.2), 0.8), 3))}
    except Exception:
        return {"times": [], "level": [], "focus": (0.5, 0.5)}


def _quiet(prof: dict, a: float, b: float) -> bool:
    """True if little moves between a and b (relative to the rest of the clip). Unknown motion counts as NOT quiet."""
    pts = [v for t, v in zip(prof.get("times", []), prof.get("level", [])) if a <= t <= b]
    if not pts or not prof.get("level"):
        return False
    lv = sorted(prof["level"])
    med = lv[len(lv) // 2]
    # removable when nothing in the gap stands out: low average OR no spike above the clip's usual movement (a jump cut loses nothing)
    return sum(pts) / len(pts) < max(1.2, 0.6 * med) or max(pts) <= 1.5 * max(med, 1.0)


def edit_plan(lines: list[dict], dur: float, prof: dict | None = None, events: list[float] | None = None) -> dict:
    """Which parts of the window [0, dur] to keep so the clip is only the necessary part.
    lines: voiced lines [{start, duration, kind}]. Returns {'keep': [(a,b)...], 'lines': retimed lines, 'dur': new length, 'saved': s}.
    Cuts: the lead-in before the first line, the tail after the last line, and quiet gaps between lines (never across an event)."""
    prof = prof or {}
    events = events or []
    ls = sorted((dict(l) for l in lines), key=lambda l: l["start"])
    if not ls:
        return {"keep": [(0.0, dur)], "lines": [], "dur": dur, "saved": 0.0}
    head = max(0.0, ls[0]["start"] - 0.2)
    last_end = ls[-1]["start"] + ls[-1].get("duration", 1.0)
    tail = min(dur, last_end + 0.5)
    cuts = []   # removed intervals (a, b) in window time
    if head > 0.3:
        cuts.append((0.0, head))
    for i in range(len(ls) - 1):
        end_i = ls[i]["start"] + ls[i].get("duration", 1.0)
        nxt = ls[i + 1]
        keep_gap = max(GAP, BEAT.get(nxt.get("kind", ""), GAP))
        a, b = end_i + keep_gap / 2, nxt["start"] - keep_gap / 2
        if b - a < 0.5:
            continue
        if any(a - 0.3 <= ev <= b + 0.3 for ev in events):
            continue
        if _quiet(prof, a, b):
            cuts.append((a, b))
    if tail < dur - 0.3:
        cuts.append((tail, dur))
    cuts.sort()
    keep, pos = [], 0.0
    for a, b in cuts:
        if a - pos > 0.05:
            keep.append((round(pos, 3), round(a, 3)))
        pos = b
    if dur - pos > 0.05:
        keep.append((round(pos, 3), round(dur, 3)))

    def new_t(t: float) -> float:
        return t - sum(min(b, t) - a for a, b in cuts if t > a)
    out = []
    for l in ls:
        d = dict(l)
        d["start"] = round(new_t(l["start"]), 3)
        out.append(d)
    new_dur = round(sum(b - a for a, b in keep), 3)
    return {"keep": keep, "lines": out, "dur": new_dur, "saved": round(dur - new_dur, 2)}


def split_for_cuts(keep: list[tuple], line_starts_new: list[float]) -> list[tuple]:
    """Split the kept parts at line starts so there is a cut (and a new framing) roughly every line. Returns [(a, b, new_t0)] where
    new_t0 is where the part starts on the output timeline. Parts shorter than MIN_PART are not split further."""
    parts, t0 = [], 0.0
    for a, b in keep:
        seg_len = b - a
        pts = [s - t0 for s in line_starts_new if t0 + MIN_PART <= s <= t0 + seg_len - MIN_PART]
        bounds = [0.0]
        for p in pts:
            if p - bounds[-1] >= MIN_PART:
                bounds.append(p)
        bounds.append(seg_len)
        for x, y in zip(bounds, bounds[1:]):
            parts.append((round(a + x, 3), round(a + y, 3), round(t0 + x, 3)))
        t0 += seg_len
    return parts


def zoom_for(i: int) -> float:
    return ZOOMS[i % len(ZOOMS)]


def box_for(src_w: int, src_h: int, layout_w: int, layout_h: int) -> tuple[int, int]:
    """Size (fw, fh) of the picture placed over the blurred background, and the aspect used to crop the source for it.
    Landscape in a vertical frame -> square (much bigger than letterboxing); otherwise the largest fit."""
    a_src = src_w / src_h
    if layout_h > layout_w and a_src > 1.2:
        return layout_w, round(layout_w * 1.25) - round(layout_w * 1.25) % 2   # 4:5 picture, bigger than a square
    a_box = a_src if not (layout_w > layout_h and a_src >= 1.5) else layout_w / layout_h
    fw = min(layout_w, round(layout_h * a_box))
    fh = min(layout_h, round(fw / a_box))
    return fw - fw % 2, fh - fh % 2


def crop_rect(src_w: int, src_h: int, box_w: int, box_h: int, zoom: float, cx: float, cy: float) -> tuple[int, int, int, int]:
    """(w, h, x, y) of the source crop with aspect box_w:box_h, zoomed in by `zoom`, centred on (cx, cy) in 0..1, kept inside the frame."""
    a = box_w / box_h
    bw = min(src_w, src_h * a)
    bh = bw / a
    cw, ch = bw / zoom, bh / zoom
    cw, ch = int(cw) - int(cw) % 2, int(ch) - int(ch) % 2
    x = int(min(max(cx * src_w - cw / 2, 0), src_w - cw))
    y = int(min(max(cy * src_h - ch / 2, 0), src_h - ch))
    return cw, ch, x, y


def map_time(keep: list[tuple], t: float):
    """Window time -> time on the edited timeline, or None if that moment was cut away."""
    acc = 0.0
    for a, b in keep:
        if a <= t <= b:
            return round(acc + (t - a), 3)
        acc += b - a
    return None
