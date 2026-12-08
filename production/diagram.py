"""Chalk diagrams that draw themselves (manim), for the long videos' `diagram` scenes (style >= 2).

Kinds (the scene's "diagram" dict, "kind" plus):
  venn      left, right, both (the overlap), optional left_notes / right_notes (short lists)
  scale     left, right, heavier ("left" / "right" / "even"): a balance that tips
  timeline  points: [{"at": "0 min", "label": "..."}]: a line that draws itself, one tick per point
  bars      bars: [{"label": "...", "value": 12}], unit ("%", " h", ...): bars that grow from the base line
  flow      boxes: ["Worry", "Stress hormones", "Racing heart"]: boxes joined by arrows (cause -> effect)

Every word is manim `Text` in the app's chalk font (Segoe Print Bold). Never `Tex` / `MathTex`: no LaTeX install is needed
(tests/test_diagram.py fails if this file uses them). The diagram is drawn in STEPS of STEP_SEC; step k appears with the script
line `at[k]` (several steps on one line follow each other). Rendered once in a child process to transparent PNG frames the size of
the long video's content panel, cached in work/diagrams/<hash>/ (frames + meta.json with the first frame of every step).
"""
import hashlib
import json
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from config import settings as S

VERSION = 5                                    # bump when the drawing changes: old caches are not reused
TEXT_K = 1.32                                  # 2026-12-08 (the human): diagram text ~30 % bigger, easy to read on a phone
ROOM_K = 1.22                                  # labels may use this much more width before they are shrunk to fit
KINDS = ("venn", "scale", "timeline", "bars", "flow")
DIA_W, DIA_H, FPS = 1130, 750, 30              # = niche_a2_long.PANEL size
STEP_SEC = 1.0
CACHE = S.WORK / "diagrams"
FONT = "Segoe Print"
LABEL_MAX = 28                                 # chars of one label / box
NOTE_MAX = 3                                   # notes per Venn side
CHALK, YELLOW, GREEN, RED, DIM = "#EEF0E4", "#FFD640", "#8CE696", "#FF786C", "#96AA9E"
NUM = re.compile(r"\d+(?:[.,]\d+)?")


# ---- the spec ---------------------------------------------------------------------------------------------------------------------
def texts(d: dict) -> list[str]:
    """Every piece of text the diagram writes on the board."""
    k = d.get("kind")
    if k == "venn":
        return [d.get("left", ""), d.get("right", ""), d.get("both", "")] + list(d.get("left_notes", [])) + list(d.get("right_notes", []))
    if k == "scale":
        return [d.get("left", ""), d.get("right", "")]
    if k == "timeline":
        return [x for p in d.get("points", []) for x in (str(p.get("at", "")), p.get("label", ""))]
    if k == "bars":
        return [x for b in d.get("bars", []) for x in (b.get("label", ""), value_text(b.get("value"), d.get("unit", "")))]
    if k == "flow":
        return list(d.get("boxes", []))
    return []


def value_text(v, unit: str = "") -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return f"{v}{unit}"


def steps(d: dict) -> int:
    """How many build steps the diagram has (each STEP_SEC long)."""
    k = d.get("kind")
    if k == "venn":
        return 3 + (1 if d.get("left_notes") or d.get("right_notes") else 0)
    if k == "scale":
        return 4
    if k == "timeline":
        return 1 + len(d.get("points", []))
    if k == "bars":
        return 1 + len(d.get("bars", []))
    if k == "flow":
        return len(d.get("boxes", []))
    return 0


def problems(d: dict, fact_says: list[str], n_lines: int, at: list | None = None) -> list[str]:
    """What is wrong with a diagram spec. fact_says = the scene's sourced fact lines: every number drawn must be said in one of them,
    and a diagram with numbers (bars, timeline) must have at least one fact line."""
    bad = []
    k = d.get("kind")
    if k not in KINDS:
        return [f"diagram kind must be one of {', '.join(KINDS)}"]
    need = {"venn": ("left", "right", "both"), "scale": ("left", "right", "heavier"), "timeline": ("points",), "bars": ("bars",),
            "flow": ("boxes",)}[k]
    bad += [f"diagram {k} needs '{f}'" for f in need if not d.get(f)]
    if bad:
        return bad
    if k == "scale" and d["heavier"] not in ("left", "right", "even"):
        bad.append("scale: heavier is left, right or even")
    if k == "venn" and (len(d.get("left_notes", [])) > NOTE_MAX or len(d.get("right_notes", [])) > NOTE_MAX):
        bad.append(f"venn: at most {NOTE_MAX} notes a side")
    if k in ("timeline", "bars") and not 2 <= len(d[need[0]]) <= 5:
        bad.append(f"{k}: 2 to 5 {need[0]}")
    if k == "flow" and not 2 <= len(d["boxes"]) <= 4:
        bad.append("flow: 2 to 4 boxes")
    if k == "bars" and any(not isinstance(b.get("value"), (int, float)) or b["value"] < 0 for b in d["bars"]):
        bad.append("bars: every value is a number >= 0")
    for x in texts(d):
        if not str(x).strip() or len(str(x)) > LABEL_MAX:
            bad.append(f"diagram text '{x}' is empty or over {LABEL_MAX} chars")
    said = " ".join(fact_says)
    said_nums = set(NUM.findall(said.replace(",", "")))
    for x in texts(d):
        for n in NUM.findall(str(x).replace(",", "")):
            if n not in said_nums:
                bad.append(f"diagram number '{n}' is not said in a sourced fact line of this scene")
    if k in ("bars", "timeline") and not fact_says:
        bad.append(f"{k} diagrams show data: the scene needs a sourced fact line")
    if at is not None:
        if len(at) != steps(d) or any(not isinstance(a, int) or not 0 <= a < n_lines for a in at) or at != sorted(at):
            bad.append(f"diagram 'at' needs {steps(d)} line indexes in order (one per step)")
    return bad


def key(d: dict) -> str:
    return hashlib.sha1(json.dumps({"v": VERSION, "d": d, "size": [DIA_W, DIA_H]}, sort_keys=True).encode()).hexdigest()[:16]


# ---- render (child process) -------------------------------------------------------------------------------------------------------
def render(d: dict, log=print) -> Path:
    """Frames dir for the diagram (renders once; cached)."""
    out = CACHE / key(d)
    if (out / "meta.json").exists():
        return out
    out.mkdir(parents=True, exist_ok=True)
    (out / "spec.json").write_text(json.dumps(d, indent=1), encoding="utf-8")
    log(f"  diagram {d['kind']}: drawing with manim -> {out.name}")
    r = subprocess.run([sys.executable, "-m", "production.diagram", str(out)], cwd=str(S.ROOT), capture_output=True, text=True)
    if r.returncode != 0 or not (out / "meta.json").exists():
        raise RuntimeError(f"diagram render failed: {(r.stderr or r.stdout)[-1500:]}")
    return out


def meta(path) -> dict:
    return _meta(str(path))


@lru_cache(maxsize=64)
def _meta(path: str) -> dict:
    return json.loads((Path(path) / "meta.json").read_text(encoding="utf-8"))


def appear_times(starts: list[float]) -> list[float]:
    """When each step starts drawing: its line's start, steps on the same line one after the other."""
    out, last = [], None
    for st in starts:
        t = st if last is None or st >= last + STEP_SEC else last + STEP_SEC
        out.append(t)
        last = t
    return out


def frame_index(m: dict, appear: list[float], t: float) -> int:
    """Frame of the diagram to show at t (-1 = nothing drawn yet)."""
    k = -1
    for i, a in enumerate(appear):
        if t >= a:
            k = i
    if k < 0:
        return -1
    first, nxt = m["marks"][k], (m["marks"][k + 1] if k + 1 < len(m["marks"]) else m["frames"])
    return min(nxt - 1, first + int((t - appear[k]) * m["fps"]))


@lru_cache(maxsize=48)
def frame(path: str, i: int):
    from PIL import Image
    return Image.open(Path(path) / f"{i:05d}.png").convert("RGBA")


def _child(out: Path) -> None:
    """Runs in its own process (manim's config is global): draws the spec and writes the frames."""
    import numpy as np
    from PIL import Image, ImageFilter
    import manim as M
    from manim.renderer.cairo_renderer import CairoRenderer
    d = json.loads((out / "spec.json").read_text(encoding="utf-8"))
    M.config.pixel_width, M.config.pixel_height, M.config.frame_rate = DIA_W, DIA_H, FPS
    M.config.frame_height = 8.0
    M.config.frame_width = 8.0 * DIA_W / DIA_H
    M.config.background_opacity = 0.0
    M.config.transparent = True
    M.config.media_dir = str(out / "_manim")
    M.config.disable_caching = True
    M.config.format = "png"
    M.config.write_to_movie = False
    M.config.save_last_frame = False
    M.config.dry_run = True                                             # no movie files: add_frame below keeps the frames
    M.config.verbosity = "ERROR"
    M.config.progress_bar = "none"
    frames, marks = [], []

    def add_frame(self, fr, num_frames=1):
        self.time += num_frames / self.camera.frame_rate
        frames.extend([fr] * num_frames)
    CairoRenderer.add_frame = add_frame

    def T(s, color=CHALK, size=0.62, max_w=None):
        rows = str(s).split("\n")                                  # each line centred under the one above
        t = M.VGroup(*[M.Text(r, font=FONT, weight=M.BOLD, color=color) for r in rows]).arrange(M.DOWN, buff=0.12).scale(size * TEXT_K)
        if max_w and t.width > max_w * ROOM_K:
            t.scale_to_fit_width(max_w * ROOM_K)
        return t

    def two(s, n=12):
        """A label longer than n chars goes on two lines (split at the middle space)."""
        w = str(s).split()
        if len(str(s)) <= n or len(w) < 2:
            return str(s)
        cut = min(range(1, len(w)), key=lambda i: abs(len(" ".join(w[:i])) - len(" ".join(w[i:]))))
        return " ".join(w[:cut]) + "\n" + " ".join(w[cut:])

    def line(a, b, color=CHALK, w=7):
        return M.Line(a, b, color=color, stroke_width=w)

    class Dia(M.Scene):
        def step(self, *anims, rt=STEP_SEC):
            marks.append(len(frames))
            self.play(*anims, run_time=rt)

        def construct(self):
            getattr(self, d["kind"])()

        def venn(self):
            L = M.Circle(radius=2.35, color=YELLOW, stroke_width=8).shift(M.LEFT * 1.55 + M.DOWN * 0.35)
            R = M.Circle(radius=2.35, color=GREEN, stroke_width=8).shift(M.RIGHT * 1.55 + M.DOWN * 0.35)
            lt = T(d["left"], YELLOW, 0.7, 3.6).next_to(L, M.UP, buff=0.12).shift(M.LEFT * 0.7)
            rt_ = T(d["right"], GREEN, 0.7, 3.6).next_to(R, M.UP, buff=0.12).shift(M.RIGHT * 0.7)
            self.step(M.Create(L), M.Write(lt))
            self.step(M.Create(R), M.Write(rt_))
            both = M.Intersection(L, R, fill_color=CHALK, fill_opacity=0.14, stroke_width=0)
            words = d["both"].split()
            half = (len(words) + 1) // 2                                   # a long overlap label goes on two lines
            both_txt = d["both"] if len(d["both"]) <= 10 or len(words) < 2 else " ".join(words[:half]) + "\n" + " ".join(words[half:])
            bt = T(both_txt, CHALK, 0.5, 1.2).move_to(both.get_center())
            self.step(M.FadeIn(both), M.Write(bt))
            notes = []
            for side, items, cx in (("l", d.get("left_notes", []), -2.4), ("r", d.get("right_notes", []), 2.4)):
                for i, n in enumerate(items):
                    notes.append(T(n, CHALK, 0.5).move_to([cx, -0.35 + 0.66 * (len(items) - 1) / 2 - 0.66 * i, 0]))
            if notes:                                                      # one size for every note: the widest one fits
                k = min(1.0, 2.05 * ROOM_K / max(n.width for n in notes))
                for n in notes:
                    n.scale(k)
            if notes:
                self.step(*[M.Write(n) for n in notes])

        def scale(self):
            base = M.VGroup(line([0, -3.2, 0], [0, 0.6, 0], DIM, 8), line([-1.3, -3.2, 0], [1.3, -3.2, 0], DIM, 8),
                            M.Triangle(color=DIM, stroke_width=7).scale(0.28).move_to([0, 0.85, 0]))
            pivot = np.array([0, 0.7, 0])

            def pan(x):
                return M.VGroup(line([x, 0.7, 0], [x - 0.95, -1.2, 0], DIM, 4), line([x, 0.7, 0], [x + 0.95, -1.2, 0], DIM, 4),
                                M.Arc(radius=1.05, start_angle=M.PI, angle=M.PI, color=CHALK, stroke_width=7).move_to([x, -1.45, 0]))
            beam = line([-3.6, 0.7, 0], [3.6, 0.7, 0], CHALK, 9)
            lp, rp = pan(-3.6), pan(3.6)
            self.step(M.Create(base), M.Create(beam), M.Create(lp), M.Create(rp))
            lt = T(d["left"], YELLOW, 0.55, 2.3).move_to([-3.6, -1.15, 0])
            rt_ = T(d["right"], GREEN, 0.55, 2.3).move_to([3.6, -1.15, 0])
            self.step(M.Write(lt))
            self.step(M.Write(rt_))
            ang = {"left": 0.16, "right": -0.16, "even": 0.0}[d["heavier"]]
            dy = 3.6 * np.sin(ang)
            anims = [M.Rotate(beam, ang, about_point=pivot)]
            for g, s_ in ((M.VGroup(lp, lt), -1), (M.VGroup(rp, rt_), 1)):
                anims.append(g.animate.shift(M.UP * (s_ * dy)))           # the heavier end goes down
            if ang == 0:
                anims = [M.Indicate(beam, color=YELLOW, scale_factor=1.03)]
            self.step(*anims, rt=STEP_SEC)

        def timeline(self):
            pts = d["points"]
            x0, x1, y = -4.8, 4.8, -0.2
            self.step(M.Create(M.Arrow([x0, y, 0], [x1 + 0.4, y, 0], color=CHALK, stroke_width=8, buff=0,
                                       max_tip_length_to_length_ratio=0.03)))
            n = len(pts)
            for i, p in enumerate(pts):
                x = x0 + 0.6 + (x1 - x0 - 1.2) * (i / max(1, n - 1))
                up = i % 2 == 0
                tick = line([x, y - 0.25, 0], [x, y + 0.25, 0], YELLOW, 8)
                at = T(p["at"], YELLOW, 0.52, 2.4).move_to([x, y + (0.75 if up else -0.75), 0])
                lab = T(p["label"], CHALK, 0.46, 2.6).move_to([x, y + (1.55 if up else -1.55), 0])
                self.step(M.Create(tick), M.Write(at), M.Write(lab))

        def bars(self):
            bs = d["bars"]
            unit = d.get("unit", "")
            top = max(b["value"] for b in bs) or 1
            y0, hmax = -2.4, 4.4
            n = len(bs)
            span = 9.4
            bw = min(1.7, span / n * 0.6)
            self.step(M.Create(line([-span / 2 - 0.2, y0, 0], [span / 2 + 0.2, y0, 0], CHALK, 8)))
            for i, b in enumerate(bs):
                x = -span / 2 + span * (i + 0.5) / n
                h = max(0.05, hmax * b["value"] / top)
                col = YELLOW if b["value"] == top else CHALK
                bar = M.Rectangle(width=bw, height=h, color=col, stroke_width=7, fill_color=col, fill_opacity=0.18)
                bar.move_to([x, y0 + h / 2, 0])
                v = T(value_text(b["value"], unit), col, 0.6, bw + 0.9).next_to(bar, M.UP, buff=0.15)
                lab = T(b["label"], CHALK, 0.5, span / n - 0.1).next_to([x, y0, 0], M.DOWN, buff=0.3)
                late = lambda a: M.smooth(min(1.0, max(0.0, (a - 0.65) / 0.35)))   # the value shows as the bar reaches it
                self.step(M.GrowFromEdge(bar, M.DOWN), M.FadeIn(v, shift=M.UP * 0.25, rate_func=late), M.Write(lab))

        def flow(self):
            bs = d["boxes"]
            n = len(bs)
            span = 11.0
            bw = min(3.2, span / n - 1.1)
            prev = None
            for i, b in enumerate(bs):
                x = -span / 2 + span * (i + 0.5) / n
                t = T(two(b), YELLOW if i == n - 1 else CHALK, 0.66, (bw - 0.4) / ROOM_K)
                box = M.RoundedRectangle(corner_radius=0.25, width=bw, height=max(1.3, t.height + 0.6),
                                         color=YELLOW if i == n - 1 else CHALK, stroke_width=7).move_to([x, 0, 0])
                t.move_to(box)
                anims = [M.Create(box), M.Write(t)]
                if prev is not None:
                    anims.insert(0, M.GrowArrow(M.Arrow(prev.get_right(), box.get_left(), color=DIM, stroke_width=9, buff=0.1,
                                                         max_tip_length_to_length_ratio=0.4, max_stroke_width_to_length_ratio=12)))
                self.step(*anims)
                prev = box

    Dia().render()
    if not frames:
        raise SystemExit("no frames")
    for i, fr in enumerate(frames):
        im = Image.fromarray(np.ascontiguousarray(fr)).convert("RGBA")
        im = im.filter(ImageFilter.GaussianBlur(0.6))                      # chalk: slightly soft, like the board's text
        im.save(out / f"{i:05d}.png", optimize=False, compress_level=1)
    bbox = Image.open(out / f"{len(frames) - 1:05d}.png").getchannel("A").point(lambda a: 255 if a > 40 else 0).getbbox()
    (out / "meta.json").write_text(json.dumps({"frames": len(frames), "fps": FPS, "marks": marks, "size": [DIA_W, DIA_H],
                                                 "kind": d["kind"], "bbox": list(bbox or (0, 0, DIA_W, DIA_H))}), encoding="utf-8")


if __name__ == "__main__":
    _child(Path(sys.argv[1]))
