"""NICHE A2 long-form: an 8-12 minute 16:9 deep dive built from one cluster of the A2 Shorts (same rows, same drawn cards, same sources).
`python cli.py niche a2 --long <script key>` renders config/niche_a2_long/<key>.json into work/niche_a2_long/<date>/<key>/.

The script is written by the agent from pages it READ (skills/niche-a2.md, "Long-form"): every factual line names its source, and
validate_script refuses unsourced fact lines, unknown terms, character names in drawing prompts and banned words.
Picture: the classroom teacher stands left and points at a content panel (cards, chalk notes, myth/fact, quotes); a full-canvas break
(chapter title, comparison table, full-screen drawing) comes at least every 60 s. Captions are timed to the spoken words (a2_sync).
Encoding: silent per-scene chunks with identical settings, joined with `-c copy`; ONE audio render (voice + effects, then music bed and
loudness) is muxed at the end, so audio cannot drift at scene joins (QC: audio and video length differ by < 50 ms).
Review only: nothing is queued, scheduled or published."""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

from config import settings as S
from production import niche_a as N

SCRIPTS = S.ROOT / "config" / "niche_a2_long"
BASE = S.WORK / "niche_a2_long"


# ---- resume (2026-12-09, the human: "when the PC goes off, don't start afresh") --------------------------------------------------
def resume_dir(key: str) -> Path | None:
    """This video's newest folder, if its render did not finish (scene chunks there, no video.mp4), else None. Only the newest one:
    once a later render finished, an older half-done folder is left alone."""
    ds = sorted(d for d in BASE.glob(f"*/{key}") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.parent.name))
    if ds and not (ds[-1] / "video.mp4").exists() and any((ds[-1] / "chunks").glob("c*.key")):
        return ds[-1]
    return None


@lru_cache(maxsize=1)
def code_hash() -> str:
    """Hash of every production / config Python file: any code change re-renders every scene (never reuse a stale picture)."""
    h = hashlib.sha1()
    for f in sorted([*(S.ROOT / "production").rglob("*.py"), *(S.ROOT / "config").glob("*.py")]):
        h.update(f.name.encode()); h.update(f.read_bytes())
    return h.hexdigest()


def chunk_key(spec: dict, si: int, f0: int, f1: int, nfr: int, code: str) -> str:
    """What scene si's chunk is made of: the scene and its neighbours, this scene's slice of every per-frame track, the other settings
    and the code. Same key = the same pictures."""
    part = {"si": si, "f0": f0, "f1": f1, "code": code, "scenes": spec["scenes"][max(0, si - 1):si + 2]}
    for k, v in spec.items():
        if k == "scenes":
            continue
        part[k] = v[f0:f1 + 1] if isinstance(v, list) and len(v) in (nfr, nfr + 1) else v
    return hashlib.sha1(json.dumps(part, sort_keys=True, default=str).encode()).hexdigest()


def chunk_done(chunk: Path, key: str) -> bool:
    k = chunk.with_suffix(".key")
    return chunk.exists() and chunk.stat().st_size > 1000 and k.exists() and k.read_text(encoding="utf-8").strip() == key
W, H, FPS = 1920, 1080, 30
EXPRESSIVE = True                            # long-form voice = Chatterbox (commentary/expressive.py), Kokoro fallback
SPEED = 1.0                                  # Kokoro speed: calm explainer pace (references: TED-Ed 133 wpm, Sprouts 123 wpm)
WPM_EST = 150                                # for planning before voicing
NARRATOR_TEMPO = 1.08                        # the human, 2026-12-21: "increase the speed of narrator little": the teacher's takes
                                             # (capped at 150 wpm when voiced) are played 8 % faster, pitch kept (atempo). Marie untouched


def narrator_fast(wav: str, tempo: float = NARRATOR_TEMPO) -> str:
    """The teacher's take sped up by `tempo` (pitch kept), cached beside it. 1.0 returns the take itself."""
    if abs(tempo - 1.0) < 1e-3:
        return wav
    src = Path(wav)
    out = src.with_name(f"{src.stem}_x{round(tempo * 100)}.wav")
    if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-filter:a", f"atempo={tempo:.4f}", str(out)], check=True)
    return str(out)
LINE_GAP, SCENE_GAP, TITLE_SEC = 0.28, 0.55, 2.6
MAX_BREAK_GAP = 60.0                         # seconds of teacher-and-panel before a full-canvas break is due
MIN_SEC, MAX_SEC = 480, 780                  # 8-13 min
MUSIC_GAIN = 0.16
SAY_MAX = 240
FULL = {"title", "table", "art"}            # full-canvas scene types (teacher hidden)
BREAKS = FULL | {"ex"}                       # a big picture on screen: counts as a visual break for the 60 s rule
TYPES = FULL | {"talk", "card", "pair", "myth", "quote", "question", "outro", "ex", "duo", "diagram"}   # ex = "you've seen this"
                                                                    # everyday scene; duo = a Marie bit (production/duo.py);
                                                                    # diagram = a chalk diagram that draws itself (production/diagram.py, style 2)
ENC = ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "20", "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", str(FPS * 2)]   # every chunk

# layout
PANEL = (730, 120, 1860, 870)               # content panel right of the teacher
FULLBOX = (90, 90, 1830, 870)
CAP_PANEL = (730, 1860)                     # caption band x-range with the teacher on screen
CAP_FULL = (210, 1710)
CAP_Y = (895, 1050)
TEACHER_X, TEACHER_H = 330, 740
BOARD_RGB = (30, 52, 42)
CHALK, YELLOW, RED, GREEN, DIM = (238, 240, 228), (255, 214, 64), (255, 120, 108), (140, 230, 150), (150, 170, 158)
F_HEAD = "C:/Windows/Fonts/ariblk.ttf"
F_CHALK = "C:/Windows/Fonts/segoeprb.ttf"   # Segoe Print Bold: hand-written chalk
F_BODY = "C:/Windows/Fonts/arialbd.ttf"
CAP_SIZE = 50
WRITE_SEC = 0.45                             # chalk write-on wipe


# ---- the script -------------------------------------------------------------------------------------------------------------------
def load_script(key: str) -> dict:
    p = SCRIPTS / f"{key}.json"
    if not p.exists():
        raise SystemExit(f"no long-form script {p.name} in config/niche_a2_long/ (write one first: skills/niche-a2.md, Long-form)")
    return json.loads(p.read_text(encoding="utf-8"))


def scripts() -> list[str]:
    return sorted(p.stem for p in SCRIPTS.glob("*.json"))


def terms_of(sc: dict, rows: list[dict]) -> dict:
    """term (lowercase) -> (row, side) for the bank rows the script uses."""
    from production import niche_a2 as A
    by_key = {A.pair_key(r): r for r in rows}
    out = {}
    for k in sc.get("rows", []):
        r = by_key.get(k)
        if r:
            out.setdefault(r["x"].lower(), (r, "x"))
            out.setdefault(r["y"].lower(), (r, "y"))
    return out


def est_sec(text: str) -> float:
    return len(text.split()) / WPM_EST * 60


def scene_est(s: dict) -> float:
    if s["type"] == "title" and not s.get("lines"):
        return TITLE_SEC
    extra = 0.0
    if s["type"] == "duo":
        from production import duo
        extra = duo.extra_sec(s)
    return sum(est_sec(l["say"]) + LINE_GAP for l in s.get("lines", [])) + SCENE_GAP + extra


def break_gaps(durs: list[float], full: list[bool]) -> list[float]:
    """Seconds of teacher-and-panel between full-canvas breaks (also before the first and after the last)."""
    gaps, run = [], 0.0
    for d, f in zip(durs, full):
        if f:
            gaps.append(run); run = 0.0
        else:
            run += d
    return gaps + [run]


OUTRO_PACE = 1.12                            # style 2: the sign-off (comment / shorts / subscribe) is said a little faster


def style(sc: dict) -> int:
    """Script style. 1 = the first long videos (dark-traits): rebuild exactly as they were. 2 = faster sign-off and sound effects that
    fit the words (production/sfx_cues.py). New scripts use 2."""
    return int(sc.get("style", 1))


def apply_style(sc: dict) -> dict:
    if style(sc) >= 2:
        for s in sc["scenes"]:
            if s["type"] == "outro":
                for l in s.get("lines", []):
                    l.setdefault("pace", OUTRO_PACE)
            if s["type"] == "title" and not s.get("lines") and getattr(S, "NO_MUSIC", False):
                s["lines"] = [title_line(s)]
    return sc


def title_line(s: dict) -> dict:
    """No music (2026-12-19) left every chapter card as 2.6 s of dead air (QC audio_gap x5 in manipulation-persuasion, 2026-12-20):
    the teacher reads the chapter out instead, "Chapter 2. Manipulation." """
    text = s.get("text", "").strip().rstrip(".!?:")
    kick = s.get("kicker", "").strip().rstrip(".!?:")
    return {"say": (f"{kick}. {text}." if kick else f"{text}."), "emotion": "excited"}


def validate_script(sc: dict, rows: list[dict] | None = None, chars: dict | None = None) -> list[str]:
    """Problems that would make the long video wrong, unsourced or unsafe (empty = fine)."""
    from production import niche_a2 as A
    rows = rows if rows is not None else A.bank()
    chars = chars if chars is not None else A.characters()
    bad = []
    for k in ("key", "title", "cluster", "rows", "sources", "scenes", "thumb", "pinned_comment"):
        if not sc.get(k):
            bad.append(f"missing {k}")
    if bad:
        return bad
    if len(sc["title"]) > 100:
        bad.append("title over 100 characters")
    keys = {A.pair_key(r) for r in rows}
    bad += [f"row '{k}' is not in the bank" for k in sc["rows"] if k not in keys]
    src = sc["sources"]
    if any(not (isinstance(u, str) and u.startswith("https://")) for u in src):
        bad.append("sources must be https links")
    elif len({A.registered_domain(u) for u in src}) < 2:
        bad.append("sources must span at least 2 sites")
    terms = terms_of(sc, rows)
    names = {c["display"].lower() for c in chars.values()} | set(chars)
    chapters = 0
    for i, s in enumerate(sc["scenes"]):
        where = f"scene {i + 1} ({s.get('type')})"
        if s.get("type") not in TYPES:
            bad.append(f"{where}: unknown type"); continue
        lines = s.get("lines", [])
        if s["type"] != "title" and not lines:
            bad.append(f"{where}: no lines")
        for j, l in enumerate(lines):
            say = l.get("say", "").strip()
            if not say or len(say) > SAY_MAX or not say.endswith((".", "!", "?")):
                bad.append(f"{where} line {j + 1}: empty, over {SAY_MAX} chars or no end punctuation")
            if N.BANNED.search(say):
                bad.append(f"{where} line {j + 1}: banned word '{N.BANNED.search(say).group(0)}'")
            if l.get("fact"):
                if not l.get("src") or any(not isinstance(x, int) or not 0 <= x < len(src) for x in l["src"]):
                    bad.append(f"{where} line {j + 1}: a fact line needs src indexes into sources")
        for t in [s.get("term"), s.get("x"), s.get("y")]:
            if t and t.lower() not in terms:
                bad.append(f"{where}: term '{t}' is not a word of the script's rows")
        if s["type"] == "title":
            chapters += 1
            if not s.get("text"):
                bad.append(f"{where}: title needs text")
        if s["type"] == "table":
            cols = s.get("cols", [])
            if len(cols) < 2 or any(len(r) != len(cols) + 1 for r in s.get("rows", [])):
                bad.append(f"{where}: every table row needs a label plus one cell per column")
            if s.get("rows") and any(not lines or not l.get("fact") for l in lines[:1]):
                bad.append(f"{where}: a table is factual: its first line must be a sourced fact line")
        if s["type"] == "art":
            a = s.get("art", "")
            if A.ART_BAD.search(a) or "figure" not in a.lower() or len(a) > A.ART_MAX:
                bad.append(f"{where}: drawing prompt must draw 'figure's, <= {A.ART_MAX} chars, no text/face/photo/trademark")
            hit = [n for n in names if re.search(rf"\b{re.escape(n.removeprefix('the '))}\b", a, re.I)]
            if hit:
                bad.append(f"{where}: drawing prompt names a character ({hit[0]})")
            if not s.get("label"):
                bad.append(f"{where}: art needs a short label")
        if s["type"] == "ex":
            a = s.get("life", "")
            if not a or A.ART_BAD.search(a) or len(a) > A.ART_MAX or N.BANNED.search(a):
                bad.append(f"{where}: everyday scene needs a 'life' prompt (<= {A.ART_MAX} chars, no text/face/photo/trademark/banned word)")
            hit = [n for n in names if re.search(rf"{re.escape(n.removeprefix('the '))}", a, re.I)]
            if hit:
                bad.append(f"{where}: everyday scene names a character ({hit[0]})")
            if not s.get("label") or len(s.get("label", "")) > 60:
                bad.append(f"{where}: everyday scene needs a short label (<= 60 chars)")
            if any(l.get("fact") for l in lines):
                bad.append(f"{where}: an everyday scene is an illustration, not a claim: no fact lines")
        if s["type"] == "myth" and (not s.get("myth") or not s.get("fact") or len(lines) < 2):
            bad.append(f"{where}: myth needs myth, fact and at least 2 lines")
        if s["type"] == "quote" and (not s.get("quote") or s.get("src") is None or not 0 <= s["src"] < len(src)):
            bad.append(f"{where}: quote needs the quote and its src index")
        if s["type"] == "diagram":
            from production import diagram as DG
            if style(sc) < 2:
                bad.append(f"{where}: diagrams need \"style\": 2")
            dg = s.get("diagram") or {}
            facts = [l["say"] for l in lines if l.get("fact") and l.get("src")]
            bad += [f"{where}: {x}" for x in DG.problems(dg, facts, len(lines), s.get("at"))]
            for x in DG.texts(dg):
                if N.BANNED.search(str(x)):
                    bad.append(f"{where}: banned word '{N.BANNED.search(str(x)).group(0)}' in the diagram")
    from commentary import expressive
    from production import duo
    bad += duo.validate(sc["scenes"], est_sec, scene_est)
    from production import sfx_cues
    bad += sfx_cues.problems(sc)
    bad += expressive.validate_tags([l for s in sc["scenes"] for l in s.get("lines", [])])
    if chapters < 3:
        bad.append("needs at least 3 chapter titles (YouTube chapters)")
    if sc["scenes"] and sc["scenes"][0]["type"] == "title":
        bad.append("open cold: the first scene is a story or question, not a chapter title")
    durs = [scene_est(s) for s in sc["scenes"]]
    total = sum(durs)
    if not MIN_SEC * 0.9 <= total <= MAX_SEC * 1.1:
        bad.append(f"estimated length {total / 60:.1f} min is outside {MIN_SEC / 60:.0f}-{MAX_SEC / 60:.0f} min")
    worst = max(break_gaps(durs, [s["type"] in BREAKS for s in sc["scenes"]]))
    if worst > MAX_BREAK_GAP * 1.1:
        bad.append(f"about {worst:.0f} s of panel without a full-canvas break (max {MAX_BREAK_GAP:.0f})")
    bad += loop_problems(sc)
    return bad


LOOP_HOOK_SEC = 20.0                   # the first question must be planted in the cold open
LOOP_MAIN_LATE = 0.8                   # the first loop (the big question) is answered in the last 20 % of the video
LOOP_MIN = 3


def loops(sc: dict) -> list[dict]:
    """Open and closed loops of a script (the human, 2026-12-20: "use open and close loop"): a line with `"loop": "open:<id>"` plants a
    question the video promises to answer, `"loop": "close:<id>"` answers it out loud. Returns [{id, open, close, open_t, close_t}]
    with the estimated seconds, in the order the loops were opened."""
    t, got = 0.0, {}
    for s in sc["scenes"]:
        lines = s.get("lines", [])
        per = scene_est(s) / max(1, len(lines)) if lines else scene_est(s)
        for l in lines:
            tag = l.get("loop", "")
            if tag:
                kind, _, lid = tag.partition(":")
                e = got.setdefault(lid, {"id": lid, "open": 0, "close": 0, "open_t": None, "close_t": None})
                e[kind] = e.get(kind, 0) + 1
                e[kind + "_t"] = e[kind + "_t"] if e[kind + "_t"] is not None else t
            t += per
        if not lines:
            t += per
    return sorted(got.values(), key=lambda e: e["open_t"] if e["open_t"] is not None else 1e9)


def loop_problems(sc: dict) -> list[str]:
    """Checked only on scripts that use loops: every question planted is answered later, exactly once; the cold open plants the first
    one; the big first question stays open until near the end; at every chapter title a loop is still open (a reason to keep watching)."""
    tags = [l.get("loop") for s in sc["scenes"] for l in s.get("lines", []) if l.get("loop")]
    if not tags and not sc.get("loops"):
        return []
    bad = [f"loop tag '{x}' must be open:<id> or close:<id>" for x in tags if not re.fullmatch(r"(open|close):[a-z0-9_-]+", x)]
    if bad:
        return bad
    ls = loops(sc)
    total = sum(scene_est(s) for s in sc["scenes"])
    for e in ls:
        if e["open"] != 1 or e["close"] != 1:
            bad.append(f"loop '{e['id']}': opened {e['open']}x and closed {e['close']}x (needs exactly one of each)")
        elif e["close_t"] <= e["open_t"]:
            bad.append(f"loop '{e['id']}' is closed before it is opened")
    if len(ls) < LOOP_MIN:
        bad.append(f"only {len(ls)} loops (at least {LOOP_MIN})")
    if bad:
        return bad
    if ls[0]["open_t"] > LOOP_HOOK_SEC:
        bad.append(f"the first loop opens at about {ls[0]['open_t']:.0f} s (plant it in the first {LOOP_HOOK_SEC:.0f} s)")
    if ls[0]["close_t"] < LOOP_MAIN_LATE * total:
        bad.append(f"the first loop '{ls[0]['id']}' closes at {ls[0]['close_t'] / total:.0%} of the video (keep it open past "
                   f"{LOOP_MAIN_LATE:.0%})")
    t = 0.0
    for s in sc["scenes"]:
        if s["type"] == "title" and not any(e["open_t"] <= t < e["close_t"] for e in ls):
            bad.append(f"chapter '{s.get('text')}' starts with no loop open (open the next question before closing the last)")
        t += scene_est(s)
    return bad


# ---- captions (wide) ----------------------------------------------------------------------------------------------------------------
@lru_cache(maxsize=64)
def font(path: str, size: int):
    from PIL import ImageFont
    return ImageFont.truetype(path, size)


def wrap(text: str, f, width: float) -> list[str]:
    out, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if cur and f.getlength(t) > width:
            out.append(cur); cur = w
        else:
            cur = t
    return out + ([cur] if cur else [])


CAP_W = (CAP_PANEL[1] - CAP_PANEL[0]) - 40
WEAK = {"a", "an", "the", "of", "to", "in", "and", "or", "is", "are", "on", "at", "with", "but", "that", "for", "your", "their", "its"}


def _fits(text: str) -> bool:
    return len(wrap(text, font(F_HEAD, CAP_SIZE), CAP_W)) <= 2


def _split(text: str) -> list[str]:
    if _fits(text):
        return [text]
    words = text.split()
    best, score = None, 1e9
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        sc = abs(len(a) - len(b)) - (40 if words[i - 1].endswith((",", ";", ":")) else 0) + (25 if words[i - 1].lower().strip(",") in WEAK else 0)
        if sc < score:
            best, score = i, sc
    return _split(" ".join(words[:best])) + _split(" ".join(words[best:]))


def cap_pieces(text: str, dur: float) -> tuple[list[str], list[float]]:
    """Wide caption pieces (<= 2 lines each at 50 px), merged while both halves would flash by, with char-share seconds as the estimate."""
    pieces = []
    for s_ in re.split(r"(?<=[.!?])\s+", " ".join(text.split())):
        pieces += _split(s_)
    changed = True
    while changed and len(pieces) > 1:
        changed = False
        tot = sum(len(p) for p in pieces)
        for i in range(len(pieces) - 1):
            m = pieces[i] + " " + pieces[i + 1]
            if min(len(pieces[i]), len(pieces[i + 1])) / tot * dur < 1.1 and _fits(m):
                pieces[i:i + 2] = [m]; changed = True
                break
    tot = sum(len(p) for p in pieces)
    return pieces, [dur * len(p) / tot for p in pieces]


# ---- the board ------------------------------------------------------------------------------------------------------------------------
def board(out: Path) -> Path:
    """Wide chalkboard: dark green with soft smudges, old erased strokes, wooden frame and chalk tray. Deterministic."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    if out.exists():
        return out
    rng = np.random.default_rng(7)
    noise = Image.fromarray((rng.normal(0, 1, (14, 24)) * 3.5 + 128).clip(0, 255).astype("uint8")).resize((W, H), Image.BICUBIC)
    base = Image.new("RGB", (W, H), BOARD_RGB)
    n = np.asarray(noise, dtype="float32") - 128
    arr = np.asarray(base, dtype="float32") + n[..., None] * np.array([0.6, 0.8, 0.7])
    im = Image.fromarray(arr.clip(0, 255).astype("uint8"))
    smudge = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(smudge)
    for _ in range(26):                                              # half-erased chalk sweeps
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        r = rng.uniform(120, 380)
        d.arc([x - r, y - r * 0.4, x + r, y + r * 0.4], rng.uniform(0, 180), rng.uniform(180, 360), fill=int(rng.uniform(14, 30)), width=int(rng.uniform(18, 50)))
    smudge = smudge.filter(ImageFilter.GaussianBlur(14))
    im.paste(Image.new("RGB", (W, H), (190, 205, 195)), (0, 0), smudge)
    dust = Image.fromarray((rng.random((H, W)) > 0.9985).astype("uint8") * 70).filter(ImageFilter.GaussianBlur(0.8))
    im.paste(Image.new("RGB", (W, H), CHALK), (0, 0), dust)
    d = ImageDraw.Draw(im)
    wood, edge = (104, 66, 38), (146, 100, 62)
    for k in range(18):                                              # frame, darker towards the board
        c = tuple(int(v * (0.75 + 0.25 * k / 18)) for v in wood)
        d.rectangle([k, k, W - 1 - k, H - 1 - k], outline=c)
    d.rectangle([18, 18, W - 19, H - 19], outline=edge, width=3)
    d.rectangle([0, H - 34, W, H], fill=(118, 76, 44))               # chalk tray
    d.line([(0, H - 34), (W, H - 34)], fill=(160, 112, 70), width=3)
    for x0, c in ((1400, (240, 240, 230)), (1460, (250, 222, 90)), (1505, (240, 160, 160))):
        d.rounded_rectangle([x0, H - 30, x0 + 44, H - 20], radius=4, fill=c)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)
    return out


# ---- drawing helpers (run in the render workers) -------------------------------------------------------------------------------------
@lru_cache(maxsize=4)
def _img(path: str, size: tuple[int, int] | None = None):
    from PIL import Image
    im = Image.open(path).convert("RGB")
    return im.resize(size, Image.LANCZOS) if size else im


@lru_cache(maxsize=512)
def text_layer(text: str, path: str, size: int, fill: tuple, max_w: int, align: str = "center", stroke: int = 0, spacing: float = 1.12):
    """RGBA layer of wrapped text (chalk look: slightly soft)."""
    from PIL import Image, ImageDraw, ImageFilter
    f = font(path, size)
    lines = wrap(text, f, max_w) or [""]
    lh = int(size * spacing * (1.35 if path == F_CHALK else 1.0))
    w = int(max(f.getlength(l) for l in lines)) + 2 * stroke + 8
    h = lh * len(lines) + 2 * stroke + int(size * 0.5)
    lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for i, l in enumerate(lines):
        x = {"center": (w - f.getlength(l)) / 2, "left": stroke + 4, "right": w - f.getlength(l) - stroke - 4}[align]
        d.text((x, stroke + i * lh), l, font=f, fill=fill + (255,), stroke_width=stroke, stroke_fill=(12, 20, 16, 255) if stroke else None)
    if path == F_CHALK:
        lay = lay.filter(ImageFilter.GaussianBlur(0.6))
    return lay


def paste_written(im, lay, x: int, y: int, age: float) -> None:
    """Chalk write-on: the layer appears left to right over WRITE_SEC."""
    k = 1.0 if age >= WRITE_SEC else max(0.0, age / WRITE_SEC)
    if k <= 0:
        return
    w = max(1, int(lay.width * k))
    part = lay.crop((0, 0, w, lay.height))
    im.paste(part, (int(x), int(y)), part)


def ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def pop(x: float) -> float:
    from production.diffshort import ease_out_back
    return ease_out_back(min(max(x, 0.0), 1.0))


def paste_card(im, path: str, cx: int, cy: int, w: int, k: float = 1.0, dim: bool = False, tilt: float = 0.0) -> None:
    from PIL import Image, ImageDraw, ImageEnhance
    if k <= 0.02:
        return
    card = _img(path)
    ww = max(8, int(w * k)); hh = max(8, int(ww * card.height / card.width))
    c = card.resize((ww, hh), Image.BILINEAR)
    if dim:
        c = ImageEnhance.Brightness(c).enhance(0.55)
    lay = Image.new("RGBA", (ww + 16, hh + 16), (0, 0, 0, 0))
    ImageDraw.Draw(lay).rounded_rectangle([10, 12, ww + 12, hh + 14], radius=22, fill=(0, 0, 0, 120))
    m = Image.new("L", (ww, hh), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, ww - 1, hh - 1], radius=20, fill=255)
    lay.paste(c, (0, 0), m)
    ImageDraw.Draw(lay).rounded_rectangle([0, 0, ww - 1, hh - 1], radius=20, outline=(240, 236, 220, 255), width=5)
    if tilt:
        lay = lay.rotate(tilt, resample=Image.BICUBIC, expand=True)
    im.paste(lay, (int(cx - lay.width / 2), int(cy - lay.height / 2)), lay)


HOT_POP = 0.08                                  # style 2: the word being said grows this much and springs back


def caption(im, text: str, full: bool, keys: tuple, band: tuple | None = None, hot: int = -1, hot_age: float = 0.0) -> None:
    """Lower-third caption: white Arial Black with a dark edge, the episode's key words in yellow (band = x-range beside the teacher).
    hot (style 2): index of the word being said in `text`; it turns yellow and pops (motion.spring), hot_age s after it began."""
    from PIL import ImageDraw
    if not text:
        return
    x0, x1 = CAP_FULL if full else (band or CAP_PANEL)
    f = font(F_HEAD, CAP_SIZE)
    lines = wrap(text, f, (x1 - x0) - 40)[:2]
    lh = int(CAP_SIZE * 1.22)
    y = CAP_Y[0] + (CAP_Y[1] - CAP_Y[0] - lh * len(lines)) / 2
    d = ImageDraw.Draw(im)
    if full:
        bw = max(f.getlength(l) for l in lines) + 70
        d.rounded_rectangle([(x0 + x1) / 2 - bw / 2, y - 14, (x0 + x1) / 2 + bw / 2, y + lh * len(lines) + 10], radius=22, fill=(14, 24, 19))
    wi, later = 0, None
    for l in lines:
        x = (x0 + x1) / 2 - f.getlength(l) / 2
        for w in l.split(" "):
            key = re.sub(r"[^a-z']", "", w.lower())
            kw = any(key.startswith(k) for k in keys) and len(key) >= 4
            if wi == hot:                                                  # drawn last, on top of its neighbours
                later = (x, y, w)
            else:
                d.text((x, y), w, font=f, fill=YELLOW if kw else (255, 255, 255), stroke_width=5, stroke_fill=(10, 16, 12))
            x += f.getlength(w + " ")
            wi += 1
        y += lh
    if later:
        from production import motion
        x, y, w = later
        k = 1 + HOT_POP * (1 - motion.spring(hot_age, freq=3.2, damping=0.5)) if hot_age < 0.6 else 1.0
        fk = font(F_HEAD, max(8, int(round(CAP_SIZE * k))))
        bb = f.getbbox("Hg")                                               # the line's ink band, so every word's box sits alike
        cx, cy = x + f.getlength(w) / 2, y + (bb[1] + bb[3]) / 2
        tw, hh = fk.getlength(w), (bb[3] - bb[1]) * k
        pad = 10 * k
        d.rounded_rectangle([cx - tw / 2 - pad, cy - hh / 2 - pad * 0.6, cx + tw / 2 + pad, cy + hh / 2 + pad * 0.6], radius=12 * k,
                            fill=YELLOW, outline=(10, 16, 12), width=3)
        bk = fk.getbbox("Hg")
        d.text((cx - tw / 2, cy - (bk[1] + bk[3]) / 2), w, font=fk, fill=(18, 22, 20))


def header(im, sp: dict, chapter: str, t: float, brand: bool = True, side_mix: float = 0.0) -> None:
    """Progress bar with chapter ticks along the top, and the chapter name top-left (above the teacher)."""
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    x0, x1, y = 40, W - 40, 30
    d.rounded_rectangle([x0, y, x1, y + 8], radius=4, fill=(18, 32, 26))
    d.rounded_rectangle([x0, y, x0 + (x1 - x0) * min(1.0, t / sp["total"]), y + 8], radius=4, fill=YELLOW)
    for c in sp["chapters"][1:]:
        cx = x0 + (x1 - x0) * c["t"] / sp["total"]
        d.rectangle([cx - 2, y - 3, cx + 2, y + 11], fill=CHALK)
    if not brand:
        return
    im_lay = text_layer("WHAT'S THE DIFFERENCE?", F_HEAD, 26, DIM, 900)
    right = side_mix > 0.5                                                 # brand + chapter sit above the teacher, on his side
    im.paste(im_lay, (W - 70 - im_lay.width if right else 70, 64), im_lay)
    if chapter:
        lay = text_layer(chapter, F_CHALK, 44, YELLOW, 620, align="right" if right else "left")
        im.paste(lay, (W - 64 - lay.width if right else 64, 100), lay)


# ---- scene painters ------------------------------------------------------------------------------------------------------------------
def _reveal(s: dict, t: float) -> tuple[int, float]:
    """(index of the line being spoken, seconds since it started); -1 before the first line."""
    idx, t0 = -1, s["start"]
    for i, l in enumerate(s.get("lines", [])):
        if t >= l["start"] - 0.05:
            idx, t0 = i, l["start"]
    return idx, t - t0


def _at(s: dict, n: int) -> list[int]:
    """Line index at which item k of n appears (s['at'] or one per line)."""
    at = s.get("at") or list(range(n))
    return [at[k] if k < len(at) else k for k in range(n)]


def paint(im, s: dict, sp: dict, t: float, panel=PANEL) -> None:
    """One scene's board at time t, plus an in-story call to action: a line with `cta` ("like", "subscribe", "comment") pops a
    pill while it is said (the human, 2026-12-08: CTAs woven into the story, not only at the end)."""
    _paint(im, s, sp, t, panel)
    lines = s.get("lines", [])
    j = max([i for i, l in enumerate(lines) if "start" in l and t >= l["start"] - 0.1] or [-1])
    if j >= 0 and lines[j].get("cta"):
        l = lines[j]
        if s["type"] == "ex":                                       # on the picture's top-right corner, clear of the caption
            bx0, by0, bx1, by1 = ex_box(panel)
            at = (bx1 - 150, by0 + 50)
        elif s["type"] in FULL:
            at = (W - 300, 150)
        else:
            at = (panel[2] - 200, panel[1] + 60)
        paint_cta_pill(im, l["cta"], at, t - l["start"], l.get("end", l["start"] + 3.0) - l["start"])


def _paint(im, s: dict, sp: dict, t: float, panel=PANEL) -> None:
    from PIL import Image, ImageDraw
    typ = s["type"]
    idx, age = _reveal(s, t)
    ts = t - s["start"]
    d = ImageDraw.Draw(im)
    px0, py0, px1, py1 = panel
    pcx = (px0 + px1) // 2
    line_start = lambda i: s["lines"][i]["start"] if 0 <= i < len(s.get("lines", [])) else s["start"]
    if typ == "title":
        k = pop(ts / 0.45)
        lay = text_layer(s.get("kicker", "").upper(), F_HEAD, 40, DIM, 1500)
        im.paste(lay, (W // 2 - lay.width // 2, 330), lay)
        big = text_layer(s["text"], F_CHALK, 112, CHALK, 1500)
        if k > 0.05:
            b = big.resize((max(1, int(big.width * k)), max(1, int(big.height * k))), Image.BILINEAR)
            im.paste(b, (W // 2 - b.width // 2, 430 + (big.height - b.height) // 2), b)
        u = ease((ts - 0.35) / 0.6)
        if u > 0:
            uw = big.width * 0.8 * u
            d.line([(W / 2 - uw / 2, 430 + big.height + 10), (W / 2 + uw / 2, 430 + big.height + 4)], fill=YELLOW, width=7)
        return
    if typ == "art":
        art = _img(s["asset"], (W, H))
        z = 1.0 + 0.16 * ease(ts / max(1.0, s["end"] - s["start"]))
        cw, ch = int(W / z), int(H / z)
        ox = int((W - cw) * (0.5 + 0.25 * (s.get("pan", 1)) * ease(ts / max(1.0, s["end"] - s["start"])) - 0.125 * s.get("pan", 1)))
        crop = art.crop((max(0, ox), (H - ch) // 2, max(0, ox) + cw, (H - ch) // 2 + ch)).resize((W, H), Image.BILINEAR)
        im.paste(crop, (0, 0))
        lay = text_layer(s["label"], F_CHALK, 62, YELLOW, 1400, stroke=3)
        paste_written(im, lay, 90, 70, ts - 0.4)
        return
    if typ == "table":
        cols, rows = s["cols"], s["rows"]
        big = TABLE_K if sp.get("hook") else 1.0                   # style 2: table text ~32 % bigger (the human, 2026-12-08)
        x0, y0, x1 = (150, 130, 1770) if big == 1.0 else (90, 120, 1830)
        lw = int(330 * (1 if big == 1.0 else 1.18))
        cw = (x1 - x0 - lw) / len(cols)
        hs = next((z for z in (int(52 * big), int(46 * big), 52, 46, 40, 36, 32, 28) if max(font(F_HEAD, z).getlength(c.upper()) for c in cols) <= cw - 24), 28)
        for j, c in enumerate(cols):
            lay = text_layer(c.upper(), F_HEAD, hs, YELLOW, int(cw - 20))
            im.paste(lay, (int(x0 + lw + cw * j + cw / 2 - lay.width / 2), y0), lay)
        rh = min(130 * big, (870 - y0 - 90) / max(1, len(rows)))
        d.line([(x0, y0 + 78), (x1, y0 + 78)], fill=CHALK, width=4)
        ats = _at(s, len(rows))
        for i, r in enumerate(rows):
            if idx < ats[i]:
                continue
            a = t - line_start(ats[i])
            y = y0 + 95 + rh * i
            lay = text_layer(r[0], F_CHALK, int(38 * big), YELLOW if big > 1 else DIM, lw - 20, align="left")
            paste_written(im, lay, x0, y, a)
            for j, cell in enumerate(r[1:]):
                lay = text_layer(cell, F_CHALK, int(38 * big), CHALK, int(cw - 30))
                paste_written(im, lay, x0 + lw + cw * j + cw / 2 - lay.width / 2, y, a - 0.15 * (j + 1))
            if i < len(rows) - 1:
                d.line([(x0, y + rh - 12), (x1, y + rh - 12)], fill=(80, 110, 95), width=2)
        for j in range(len(cols)):
            xx = x0 + lw + cw * j
            d.line([(xx, y0 - 10), (xx, y0 + 95 + rh * len(rows) - 20)], fill=(80, 110, 95), width=2)
        return
    if typ == "card":
        k = pop((ts - 0.05) / 0.4)
        lay = text_layer(s["term"].upper(), F_HEAD, 58, YELLOW, 600)
        im.paste(lay, (px0 + 290 - lay.width // 2, py0 - 10), lay)
        paste_card(im, s["cards"][s["term"].lower()], px0 + 290, py0 + 330, 570, k)
        pts = s.get("points", [])
        ats = _at(s, len(pts))
        y = py0 + 70
        for i, ptxt in enumerate(pts):
            if idx < ats[i]:
                continue
            lay = text_layer("• " + ptxt, F_CHALK, 40, CHALK, 500, align="left")
            paste_written(im, lay, px0 + 620, y, t - line_start(ats[i]))
            y += lay.height + 18
        return
    if typ == "pair":
        focus = s["lines"][idx].get("focus") if idx >= 0 else None
        for side, cx, delay in (("x", px0 + 270, 0.0), ("y", px1 - 270, 0.25)):
            k = pop((ts - delay) / 0.4)
            on = focus in (None, side)
            grow = 1.06 if focus == side else 1.0
            term = s[side]
            lay = text_layer(term.upper(), F_HEAD, 54, YELLOW if on else DIM, 540)
            im.paste(lay, (cx - lay.width // 2, py0 - 10), lay)
            paste_card(im, s["cards"][term.lower()], cx, py0 + 320, int(530 * grow), k, dim=not on)
        vs = text_layer("VS", F_HEAD, 64, (255, 255, 255), 200, stroke=4)
        vk = pop((ts - 0.5) / 0.35)
        if vk > 0.05:
            v = vs.resize((max(1, int(vs.width * vk)), max(1, int(vs.height * vk))))
            d.ellipse([pcx - 62, py0 + 258, pcx + 62, py0 + 382], fill=(200, 40, 40), outline=(255, 255, 255), width=5)
            im.paste(v, (pcx - v.width // 2, py0 + 320 - v.height // 2 - 6), v)
        note = s.get("note")
        if note and idx >= s.get("note_at", 0):
            lay = text_layer(note, F_CHALK, 40, CHALK, px1 - px0 - 40)
            paste_written(im, lay, pcx - lay.width // 2, py0 + 640, t - line_start(s.get("note_at", 0)))
        return
    if typ == "myth":
        flip = s.get("flip", 1)
        flipped = idx >= flip
        tag = "FACT" if flipped else "MYTH"
        col, bg = (GREEN, (24, 60, 42)) if flipped else (RED, (78, 28, 28))
        k = pop((t - line_start(flip if flipped else 0)) / 0.35)
        d.rounded_rectangle([pcx - 170, py0, pcx + 170, py0 + 110], radius=24, fill=bg, outline=(246, 240, 225), width=6)
        lay = text_layer(tag, F_HEAD, int(70 * min(1.1, max(0.3, k))), col, 320)
        im.paste(lay, (pcx - lay.width // 2, py0 + 55 - lay.height // 2), lay)
        my = text_layer("\u201c" + s["myth"] + "\u201d", F_CHALK, 46, DIM if flipped else CHALK, px1 - px0 - 80)
        im.paste(my, (pcx - my.width // 2, py0 + 150), my)
        if flipped:
            yy = py0 + 150 + my.height // 2
            a = ease((t - line_start(flip)) / 0.3)
            d.line([(pcx - my.width / 2, yy), (pcx - my.width / 2 + my.width * a, yy - 6)], fill=RED, width=7)
            fa = text_layer(s["fact"], F_CHALK, 50, GREEN, px1 - px0 - 80)
            paste_written(im, fa, pcx - fa.width // 2, py0 + 190 + my.height, t - line_start(flip) - 0.2)
        return
    if typ == "quote":
        k = ease(ts / 0.4)
        box = [px0 + 20, py0 + 40, px1 - 20, py1 - 70]
        d.rounded_rectangle(box, radius=26, outline=CHALK, width=4)
        q = text_layer("\u201c", F_HEAD, 150, YELLOW, 200)
        im.paste(q, (box[0] + 30, box[1] - 30), q)
        lay = text_layer(s["quote"], F_CHALK, 50, CHALK, box[2] - box[0] - 160)
        paste_written(im, lay, pcx - lay.width // 2, box[1] + 110, ts - 0.2)
        by = text_layer("— " + s["by"], F_BODY, 34, YELLOW, box[2] - box[0] - 160)
        if k > 0.5:
            im.paste(by, (pcx - by.width // 2, box[3] - 90), by)
        return
    if typ == "ex":
        b = ex_box(panel)
        k = pop(ts / 0.45)
        lab = text_layer("YOU'VE SEEN THIS", F_HEAD, 34, (30, 25, 10), 600)
        chip_w = lab.width + 40
        d.rounded_rectangle([pcx - chip_w / 2, py0 - 6, pcx + chip_w / 2, py0 + 46], radius=24, fill=YELLOW)
        im.paste(lab, (int(pcx - lab.width / 2), int(py0 + 20 - lab.height / 2)), lab)
        if s.get("asset") and k > 0.02:
            pic = _img(s["asset"])
            dur = max(1.0, s["end"] - s["start"])
            z = 1.0 + 0.10 * ease(ts / dur)                                  # slow push-in all scene long
            cw, ch = pic.width / z, pic.height / z
            ox = (pic.width - cw) * (0.5 + 0.3 * (s.get("pan", 1)) * (ease(ts / dur) - 0.5))
            crop = pic.crop((int(ox), int((pic.height - ch) / 2), int(ox + cw), int((pic.height + ch) / 2)))
            bw, bh = b[2] - b[0], b[3] - b[1]
            ww, hh = max(8, int(bw * k)), max(8, int(bh * k))
            c = crop.resize((ww, hh), Image.BILINEAR)
            m = Image.new("L", (ww, hh), 0)
            ImageDraw.Draw(m).rounded_rectangle([0, 0, ww - 1, hh - 1], radius=22, fill=255)
            cx_, cy_ = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            d.rounded_rectangle([cx_ - ww / 2 + 10, cy_ - hh / 2 + 12, cx_ + ww / 2 + 10, cy_ + hh / 2 + 12], radius=22, fill=(0, 0, 0))
            im.paste(c, (int(cx_ - ww / 2), int(cy_ - hh / 2)), m)
            d.rounded_rectangle([cx_ - ww / 2, cy_ - hh / 2, cx_ + ww / 2, cy_ + hh / 2], radius=22, outline=(240, 236, 220), width=5)
        lay = text_layer(s.get("label", ""), F_CHALK, 50, CHALK, px1 - px0 - 40)
        paste_written(im, lay, pcx - lay.width // 2, b[3] + 22, ts - 0.5)
        return
    if typ == "diagram":
        from production import diagram as DG
        if s.get("dia_dir"):
            m = DG.meta(s["dia_dir"])
            appear = DG.appear_times([line_start(a) for a in _at(s, len(m["marks"]))])
            i = DG.frame_index(m, appear, t)
            if i >= 0:
                fr = DG.frame(s["dia_dir"], i)
                im.paste(fr, (px0, py0), fr)
        return
    if typ == "question":
        hook = sp.get("hook") and s["start"] < 0.5                  # style 2 opener: readable and complete on frame 0
        k = 1.0 + 0.10 * math.sin(2 * math.pi * ts / 1.6) ** 2 if hook else pop(ts / 0.4)   # the "?" keeps pulsing
        q = text_layer("?", F_HEAD, int(240 * max(0.2, k)), YELLOW, 400, stroke=6)
        im.paste(q, (pcx - q.width // 2, py0 - 10 - (q.height - 240) // 2 if hook else py0 - 10), q)
        lay = text_layer(s.get("q", ""), F_CHALK, 72 if hook else 60, CHALK, px1 - px0 - 60)
        paste_written(im, lay, pcx - lay.width // 2, py0 + 330, 99.0 if hook else ts - 0.3)
        return
    if typ == "duo":                                                # never an empty board while Marie is on (the human, 2026-12-08)
        paint_recap(im, s, sp, t, panel)
        return
    if typ in ("talk", "outro"):
        words = s.get("words", [])
        ats = _at(s, len(words))
        y = py0 + 40
        for i, wtxt in enumerate(words):
            if idx < ats[i]:
                continue
            a = t - line_start(ats[i])
            if typ == "outro":
                f = font(F_HEAD, 54)
                bw = f.getlength(wtxt) + 90
                kk = pop(a / 0.35)
                if kk > 0.05:
                    pill = Image.new("RGBA", (int(bw) + 10, 110), (0, 0, 0, 0))
                    pd = ImageDraw.Draw(pill)
                    pd.rounded_rectangle([0, 0, bw, 100], radius=50, fill=(210, 40, 40) if i == len(words) - 1 else (250, 205, 40),
                                         outline=(255, 255, 255), width=6)
                    pd.text((bw / 2, 50), wtxt, font=f, fill=(255, 255, 255) if i == len(words) - 1 else (30, 25, 10), anchor="mm")
                    pill = pill.resize((max(1, int(pill.width * kk)), max(1, int(pill.height * kk))))
                    im.paste(pill, (pcx - pill.width // 2, y + 55 - pill.height // 2), pill)
                y += 150
                continue
            big = i == 0 and s.get("headline", True)
            lay = text_layer(wtxt, F_CHALK, 74 if big else 52, YELLOW if big else CHALK, px1 - px0 - 40)
            paste_written(im, lay, pcx - lay.width // 2, y, a)
            y += lay.height + (34 if big else 20)
        return


_RECAP = {}


def recap_box(panel) -> tuple[int, int, int, int]:
    """The far side of the board from the prof (Marie stands between him and it)."""
    return (1120, 150, 1840, 640) if panel[0] > 400 else (80, 150, 800, 640)


def _recap_layer(sp: dict, si: int):
    """The last teaching panel before duo scene si, as it looked when it ended, shrunk to a pinned card."""
    from PIL import Image
    from production import stage as G
    key = (id(sp), si)
    if key in _RECAP:
        return _RECAP[key]
    scenes = sp["scenes"]
    prev = next((scenes[i] for i in range(si - 1, -1, -1) if scenes[i]["type"] not in FULL | {"duo", "title"}), None)
    lay = None
    if prev is not None:
        canvas = _img(sp["bg"]).copy()
        pnl = G.PANELS["L"]
        paint(canvas, prev, sp, prev["end"] - 0.05, pnl)
        x0, y0, x1, y1 = pnl
        crop = canvas.crop((x0 - 10, y0 - 10, x1 + 10, y1 + 10)).convert("RGBA")
        lay = crop
    _RECAP[key] = lay
    return lay


def paint_recap(im, s: dict, sp: dict, t: float, panel) -> None:
    """Duo scene board: a pinned 'SO FAR' card of the last lesson panel (or the scene's own `notes`, written up as the lines are
    said), with a yellow chalk ring that flashes on every new line so the board keeps moving while Marie talks."""
    from PIL import Image, ImageDraw
    bx0, by0, bx1, by1 = recap_box(panel)
    si = sp["scenes"].index(s) if s in sp["scenes"] else next(i for i, x in enumerate(sp["scenes"]) if x["start"] == s["start"])
    d = ImageDraw.Draw(im)
    lines = s.get("lines", [])
    j = max([i for i, l in enumerate(lines) if t >= l["start"] - 0.1] or [-1])
    breathe = 1.0 + 0.015 * math.sin(2 * math.pi * (t - s["start"]) / 1.7)
    if s.get("notes"):
        notes = s["notes"]
        y = by0 + 20
        head = text_layer(notes[0], F_CHALK, 58, YELLOW, bx1 - bx0 - 40)
        im.paste(head, ((bx0 + bx1) // 2 - head.width // 2, y), head)
        y += head.height + 26
        for i, n in enumerate(notes[1:]):
            at = min(i, max(0, len(lines) - 1))
            if j < at:
                break
            lay = text_layer("• " + n, F_CHALK, 46, CHALK, bx1 - bx0 - 60, align="left")
            paste_written(im, lay, bx0 + 30, y, t - lines[at]["start"])
            y += lay.height + 18
    else:
        lay = _recap_layer(sp, si)
        if lay is None:
            return
        w = int((bx1 - bx0) * breathe)
        h = int(lay.height * w / lay.width)
        card = lay.resize((w, h), Image.BILINEAR)
        cx, cy = (bx0 + bx1) // 2, by0 + (by1 - by0) // 2 + 20
        im.paste(card, (cx - w // 2, cy - h // 2), card)
        d.rectangle((cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2), outline=CHALK, width=4)
        for tx in (cx - w // 2 + 30, cx + w // 2 - 90):                   # two strips of tape
            d.rectangle((tx, cy - h // 2 - 14, tx + 60, cy - h // 2 + 12), fill=(230, 220, 180))
        tag = text_layer("SO FAR", F_HEAD, 34, YELLOW, 300)
        im.paste(tag, (cx - tag.width // 2, cy - h // 2 - tag.height - 22), tag)
    if j >= 0:                                                            # a ring flashes on every new line
        age = t - lines[j]["start"]
        if 0 <= age < 0.9:
            chalk_ring_box(im, (bx0 - 10, by0 - 50, bx1 + 10, by1 + 20), age / 0.45)


CTA_TEXT = {"like": "TAP LIKE", "subscribe": "SUBSCRIBE", "comment": "COMMENT BELOW"}


def paint_cta_pill(im, kind: str, centre, age: float, dur: float) -> None:
    """A red pill that pops in (overshoot) on a duo line with `cta`, pulses once a second, and pops out after the line."""
    from PIL import Image, ImageDraw
    from production import stage as G
    if age < 0 or age > dur + 0.6:
        return
    k = G.out_back(min(1.0, age / 0.3)) if age < 0.3 else 1.0
    if age > dur + 0.3:
        k = max(0.0, 1.0 - (age - dur - 0.3) / 0.3)
    k *= 1.0 + 0.05 * math.sin(2 * math.pi * age)
    if k <= 0.02:
        return
    txt = text_layer(CTA_TEXT.get(kind, kind.upper()), F_HEAD, 60, (255, 255, 255), 900)
    pw, ph = txt.width + 90, txt.height + 44
    pill = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pill)
    pd.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=ph // 2, fill=(214, 38, 38), outline=(255, 255, 255), width=5)
    pill.paste(txt, ((pw - txt.width) // 2, (ph - txt.height) // 2), txt)
    pill = pill.resize((max(1, int(pw * k)), max(1, int(ph * k))), Image.BILINEAR)
    im.paste(pill, (int(centre[0] - pill.width / 2), int(centre[1] - pill.height / 2)), pill)


def chalk_ring_box(im, box, k: float) -> None:
    from production import stage as G
    G.chalk_ring(im, box, k)


def ex_box(panel) -> tuple[int, int, int, int]:
    px0, py0, px1, py1 = panel
    pcx = (px0 + px1) // 2
    bw = min(px1 - px0 - 60, 1000)
    bh = int(bw * 9 / 16)
    return (pcx - bw // 2, py0 + 66, pcx + bw // 2, py0 + 66 + bh)


def _card_h(w: int) -> int:
    return int(w * 692 / 812)                       # drawn cards are 812 x 692


def items(s: dict, panel) -> list[tuple[str, tuple, int]]:
    """(id, box, line index it appears at) of every item a stick can point at, using the same geometry as `paint`."""
    px0, py0, px1, py1 = panel
    pcx = (px0 + px1) // 2
    typ = s["type"]
    out = []
    if typ == "pair":
        for side, cx in (("x", px0 + 270), ("y", px1 - 270)):
            h = _card_h(530)
            out.append((side, (cx - 265, py0 + 320 - h // 2, cx + 265, py0 + 320 + h // 2), 0))
    elif typ == "card":
        h = _card_h(570)
        out.append(("card", (px0 + 5, py0 + 330 - h // 2, px0 + 575, py0 + 330 + h // 2), 0))
        pts = s.get("points", [])
        ats = _at(s, len(pts))
        y = py0 + 70
        for i, ptxt in enumerate(pts):
            lay = text_layer("• " + ptxt, F_CHALK, 40, CHALK, 500, align="left")
            out.append((f"p{i}", (px0 + 620, y, px0 + 620 + lay.width, y + lay.height), ats[i]))
            y += lay.height + 18
    elif typ in ("talk", "outro"):
        words = s.get("words", [])
        ats = _at(s, len(words))
        y = py0 + 40
        for i, wtxt in enumerate(words):
            if typ == "outro":
                bw = font(F_HEAD, 54).getlength(wtxt) + 90
                out.append((f"w{i}", (pcx - bw / 2, y + 5, pcx + bw / 2, y + 105), ats[i]))
                y += 150
                continue
            big = i == 0 and s.get("headline", True)
            lay = text_layer(wtxt, F_CHALK, 74 if big else 52, CHALK, px1 - px0 - 40)
            out.append((f"w{i}", (pcx - lay.width / 2, y, pcx + lay.width / 2, y + lay.height), ats[i]))
            y += lay.height + (34 if big else 20)
    elif typ == "myth":
        my = text_layer("“" + s.get("myth", "") + "”", F_CHALK, 46, CHALK, px1 - px0 - 80)
        out.append(("myth", (pcx - my.width / 2, py0 + 150, pcx + my.width / 2, py0 + 150 + my.height), 0))
        fa = text_layer(s.get("fact", ""), F_CHALK, 50, GREEN, px1 - px0 - 80)
        y = py0 + 190 + my.height
        out.append(("fact", (pcx - fa.width / 2, y, pcx + fa.width / 2, y + fa.height), s.get("flip", 1)))
    elif typ == "quote":
        out.append(("quote", (px0 + 20, py0 + 40, px1 - 20, py1 - 70), 0))
    elif typ == "question":
        lay = text_layer(s.get("q", ""), F_CHALK, 60, CHALK, px1 - px0 - 60)
        out.append(("q", (pcx - lay.width / 2, py0 + 330, pcx + lay.width / 2, py0 + 330 + lay.height), 0))
    elif typ == "ex":
        out.append(("pic", ex_box(panel), 0))
    elif typ == "diagram":                                     # the drawing's own outline (meta bbox), else the panel
        from production import diagram as DG
        bx = DG.meta(s["dia_dir"]).get("bbox") if s.get("dia_dir") else None
        out.append(("dia", (px0 + bx[0], py0 + bx[1], px0 + bx[2], py0 + bx[3]) if bx else (px0 + 60, py0 + 60, px1 - 60, py1 - 80), 0))
    return out


PICTURE_ITEMS = ("x", "y", "card", "pic", "quote")         # touched inside their edge; everything else (a diagram too) is aimed like
                                                           # a line of text: the tip stops just before its words


def line_target(s: dict, j: int) -> str | None:
    """Which item line j is about: an explicit `point`, the pair focus, else the item that appears with this line."""
    l = s["lines"][j]
    if "point" in l:
        return l["point"]
    typ = s["type"]
    if typ == "pair":
        return l.get("focus")
    if typ in ("ex", "quote", "question", "diagram") and j == 0:
        return {"ex": "pic", "quote": "quote", "question": "q", "diagram": "dia"}[typ]
    if typ == "myth":
        f = s.get("flip", 1)
        return "myth" if j == 0 else ("fact" if j == f else None)
    for iid, _, at in items(s, PANEL):
        if at == j and iid not in ("x", "y", "card"):
            return iid
    if typ == "card" and j == 0:
        return "card"
    return None


def render_frames(job: dict) -> int:
    """Worker: render frames [f0, f1) of the episode (spec loaded once per process)."""
    from PIL import Image
    from production import stage as G
    sp = _spec(job["spec"])
    from production import profpose
    if profpose.BLEND != bool(sp.get("blend")):         # style >= 2: the prof's mouth keeps his own moustache (profpose.blend)
        profpose.BLEND = bool(sp.get("blend"))
        profpose.mouth.cache_clear(); G._mouth.cache_clear()
    bg = _img(sp["bg"])
    keys = tuple(sp["keys"])
    for f in range(job["f0"], job["f1"]):
        t = f / FPS
        si = sp["scene_at"][f]
        s = sp["scenes"][si]
        im = bg.copy()
        full = s["type"] in FULL
        mix = sp["side_mix"][f]
        panel = G.panel_at(mix)
        paint(im, s, sp, t, panel)
        if not full and sp["t_pose"][f]:
            if sp["ring"][f] and s["type"] != "diagram":   # a diagram draws itself: a ring round it would circle empty board
                G.chalk_ring(im, sp["ring"][f], (t - sp["ring_t0"][f]) / 0.4)
            G.draw_teacher(im, {"pose": sp["t_pose"][f], "vis": sp["vis"][f], "mirror": sp["t_mirror"][f], "cx": sp["t_cx"][f],
                                "t_vis": t - sp["vis_t0"][f], "age": t - sp["pose_t0"][f], "lvl": sp["lvl"][f], "walk": sp["t_walk"][f],
                                "aim": sp["t_aim"][f], "aim_age": t - (sp["t_aim_t0"][f] or t),
                                "tap_age": t - (sp["ring_t0"][f] or t) + 0.25, "blink": sp["blink"][f] if sp.get("blink") else 0.0,
                                "nod": sp["nod"][f] if sp.get("nod") else 0.0})
        if not full and sp.get("m_pose") and (sp["m_pose"][f] or sp["bubble"][f] or (sp.get("ringing") and sp["ringing"][f])
                                              or (sp.get("glass") and sp["glass"][f])):   # his ringing phone, a glass in flight
            from production import duo
            duo.draw(im, sp, f, t)
        z = sp["zoom"][f]
        if z > 1.001:                                 # camera push: crop around the focus, scale back up
            fx, fy = sp["zfocus"][f]
            cw, ch = W / z, H / z
            x0 = min(max(fx - cw / 2, 0), W - cw); y0 = min(max(fy - ch / 2, 0), H - ch)
            im = im.resize((W, H), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
        if sp.get("finish"):                          # colour finish (production/finish.py), under the text
            from production import finish
            im = finish.apply(im)
        header(im, sp, "" if full else sp["chapter_at"][f], t, brand=not full, side_mix=mix)
        hot = sp["cap_hot"][f] if sp.get("cap_hot") else (-1, 0.0)
        caption(im, sp["cap"][f], full, keys, G.caps_at(mix), hot[0], t - hot[1])
        im.save(Path(job["dir"]) / f"f{f - job['base']:05d}.jpg", quality=90)
    return job["f1"] - job["f0"]


@lru_cache(maxsize=1)
def _spec(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ---- assets -------------------------------------------------------------------------------------------------------------------------
def cards_for(sc: dict, rows: list[dict], out: Path, log=print) -> tuple[dict, list[str], list[str]]:
    """Drawn cards for every word of the script's rows (the Shorts' cards, from the same cache). -> ({term: path}, credits, flags)."""
    from production import niche_a2 as A, niche_a as N
    chars = A.characters()
    by_key = {A.pair_key(r): r for r in rows}
    use = [by_key[k] for k in sc["rows"]]
    arts = A.draw_arts(use, log)
    cards, credits, flags = {}, [], []
    for r in use:
        # each pair in its own folder: a word in two pairs (Persuasion vs Manipulation, Persuasion vs Coercion) used to overwrite the
        # first pair's card file with the second's (Morpheus never appeared, 2026-12-21). The first pair's card is the word's card.
        p = A.prepare_pair(r, out / "img" / N.slug(A.pair_key(r)), set(), chars, log, arts=arts)
        cards.setdefault(r["x"].lower(), p["a_img"]); cards.setdefault(r["y"].lower(), p["b_img"])
        credits += [c for c in p["credits"] if c not in credits]; flags += p["flags"]
    return cards, credits, flags


def art_for(sc: dict, out: Path, log=print) -> tuple[dict, list[str]]:
    """Full-screen chalk drawings for the `art` scenes (1920x1088 Z-Image, screened). Missing ones turn the scene into a chapter-style card."""
    from production import a2_gen as G, niche_a2 as A
    want = [s for s in sc["scenes"] if s["type"] == "art"]
    if not want:
        return {}, []
    cached = all((A.ART_DIR / f"long_{hashlib.sha1(x['art'].encode()).hexdigest()[:10]}_0.png").exists() for x in want)
    ok = cached or G.require(log, "the long-form drawings")             # every picture cached: no GPU needed; else start ComfyUI
    files, flags = {}, []
    try:
        for s in want:
            for i in range(A.ART_TRIES):
                dest = A.ART_DIR / f"long_{hashlib.sha1(s['art'].encode()).hexdigest()[:10]}_{i}.png"
                if not ok and not (dest.exists() and dest.stat().st_size > 10_000):
                    break
                try:
                    files.setdefault(s["art"], []).append(G.generate(s["art"], dest, i, size=(1920, 1088)))
                except Exception as e:
                    log(f"  drawing failed: {str(e)[:80]}"); break
    finally:
        if ok:
            G.free()
    if not ok and not files:
        return {}, [f"no full-screen drawings: {why}"]
    picked = {}
    for s in want:
        for c in files.get(s["art"], []):
            v = G.screen_art(c, s["label"], s["art"])
            if v["ok"]:
                dest = out / "img" / f"art_{len(picked):02d}.png"
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(Path(c).read_bytes())
                picked[s["art"]] = str(dest)
                if not v["checked"]:
                    flags.append(f"drawing '{s['label']}' not machine-checked, eyeball it")
                break
            log(f"  skipped a drawing for '{s['label']}': {v['why']}")
        else:
            flags.append(f"no drawing passed for '{s['label']}': shown as a chapter-style card")
    return picked, flags


# ---- the teacher's track (side, walk, pose, stick, mouth, camera) ---------------------------------------------------------------------
GESTURE_SEC_1 = 2.4
GESTURE_SEC = GESTURE_SEC_1                    # a teacher who is not pointing changes gesture this often (picture changes every 2-3 s)
EMOTION_POSE = {"surprised": "shock", "excited": "cheer", "warm": "laugh", "curious": "think", "serious": "explain2", "calm": "explain"}


def scene_side(s: dict, k: int) -> str:
    """Where the teacher stands when the scene opens: its own `side`, else the side of the first line that names one (pair focus),
    else alternate. Starting on the first focus's side avoids a walk out and straight back across the cards."""
    if s.get("side"):
        return s["side"]
    for j, l in enumerate(s.get("lines", [])):
        ls = line_side(s, j, "")
        if ls:
            return ls
    return "L" if k % 2 == 0 else "R"


def line_side(s: dict, j: int, cur: str) -> str:
    l = s["lines"][j]
    if l.get("side"):
        return l["side"]
    if s["type"] == "pair":
        f = l.get("focus")
        return {"x": "L", "y": "R"}.get(f, cur)
    return cur


def gesture_cycle(l: dict, s: dict, j: int) -> list[str]:
    """Poses a non-pointing line cycles through (every GESTURE_SEC)."""
    from production import profpose
    have = set(profpose.names())
    first = l.get("pose") or EMOTION_POSE.get(l.get("emotion", ""))
    if not first:
        if l["say"].rstrip().endswith("?"):
            first = "shrug"
        elif s["type"] == "outro":
            first = "wave"
        elif s["type"] == "question":
            first = "think"
    from production.stage import GESTURES
    rot = GESTURES[(j * 3) % len(GESTURES):] + GESTURES[:(j * 3) % len(GESTURES)]
    seq = ([first] if first else []) + [g for g in rot if g != first]
    if s["type"] == "outro":
        seq = ["wave", "wave2", "cheer", "wave"]
    return [p for p in seq if p in have] or ["idle"]


def teacher_track(scenes: list[dict], voiced: dict, nfr: int, spans: dict, cues: dict | None = None, sty: int = 1) -> dict:
    """Per-frame teacher state + panel slide + stick aim + chalk rings + camera, from the laid-out scenes."""
    import numpy as np
    from production import duo, stage as G, teacher, visemes
    tr = {k: [None] * nfr for k in ("pose", "mirror", "cx", "walk", "aim", "aim_t0", "ring", "ring_t0", "zoom", "focus")}
    side_mix = [0.0] * nfr
    vis = ["rest"] * nfr
    lvl = [0.0] * nfr
    pose_t0 = [0.0] * nfr
    vis_t0 = [0.0] * nfr
    side = "L"
    k_panel = 0
    taps, steps = [], []
    last_pose, last_pose_t, was_vis, vt0 = None, 0.0, False, 0.0
    for si, s in enumerate(scenes):
        f0 = int(round(s["start"] * FPS)); f1 = min(nfr, int(round(s["end"] * FPS))) if si + 1 < len(scenes) else nfr
        if si + 1 < len(scenes):
            f1 = min(nfr, int(round(scenes[si + 1]["start"] * FPS)))
        full = s["type"] in FULL
        if full:
            for f in range(f0, f1):
                side_mix[f] = 0.0 if side == "L" else 1.0
            was_vis = False
            continue
        if s["type"] == "duo":                                      # a Marie bit: production/duo.track fills these frames
            for f in range(f0, f1):
                side_mix[f] = 0.0 if side == "L" else 1.0
                if not was_vis:
                    vt0, was_vis = f / FPS, True
                vis_t0[f] = vt0
            continue
        want = scene_side(s, k_panel); k_panel += 1
        lines = s.get("lines", [])
        # side changes: at the scene start and at lines that switch sides (pairs)
        plan = []                                                    # (t_change, new_side)
        cur = want
        if want != side:
            plan.append((s["start"], want))
        for j in range(len(lines)):
            ns = line_side(s, j, cur)
            if ns != cur:
                plan.append((lines[j]["start"] - 0.35, ns)); cur = ns
        # mouth + loudness for the scene's lines
        for l in lines:
            v = voiced[duo.vkey(l)]
            nf = int(v["dur"] * FPS)
            lv = teacher.levels(v["data"], v["sr"], nf, FPS)
            sp_ = spans.get(duo.vkey(l)) or []
            cu = (cues or {}).get(duo.vkey(l))                     # style >= 2: Rhubarb's cues from the recording
            vv = visemes.frames(sp_, lv, FPS, segs=cu) if (sp_ or cu) else visemes.from_loudness(lv)
            b = int(round(l["start"] * FPS))
            for k2 in range(nf):
                if b + k2 < nfr:
                    vis[b + k2], lvl[b + k2] = vv[k2], float(lv[k2])
        pi = 0
        walk_from, walk_t0, walk_to = None, None, None
        for f in range(f0, f1):
            t = f / FPS
            if not was_vis:                                          # style 2 opener: already standing on frame 0 (no rise from below)
                vt0, was_vis = (t - 0.45 if sty >= 2 and t < 0.5 else t), True
            while pi < len(plan) and t >= plan[pi][0]:
                walk_from, walk_t0, walk_to = side, plan[pi][0], plan[pi][1]
                steps.append(plan[pi][0]); side = walk_to; pi += 1
            walking = walk_t0 is not None and t < walk_t0 + G.WALK_SEC and walk_from != walk_to
            if walking:
                u = (t - walk_t0) / G.WALK_SEC
                e = G.ease(u)
                a, b = (0.0, 1.0) if walk_to == "R" else (1.0, 0.0)
                mix = a + (b - a) * e
                cx = G.SIDE_CX["L"] + (G.SIDE_CX["R"] - G.SIDE_CX["L"]) * mix
                p_ = ("walk1", "walk2", "walk3", "walk2")[int((t - walk_t0) * 10) % 4]
                mirror = WALK_MIRROR[walk_to]
                tr["walk"][f] = u
                aim = None
            else:
                mix = 0.0 if side == "L" else 1.0
                cx = G.SIDE_CX[side]
                mirror = side == "R"
                tr["walk"][f] = -1
                panel = G.panel_at(mix)
                # the line being spoken (or the last one, during the gap)
                j = -1
                for jj, l in enumerate(lines):
                    if t >= l["start"] - 0.12:
                        j = jj
                aim = None
                if j >= 0:
                    l = lines[j]
                    tid = line_target(s, j)
                    box = next((b_ for iid, b_, _ in items(s, panel) if iid == tid), None) if tid else None
                    if box and t < l["end"] + 0.2:
                        aim = G.aim_point(box, side, text=tid not in PICTURE_ITEMS)
                        p_ = G.choose_point(mirror, cx, aim)
                        if tr["aim_t0"][f - 1] is None or tr["ring"][f - 1] != list(box) or f == f0:
                            a_t0, r_t0 = t, t + 0.25
                            taps.append(t + 0.5)
                        else:
                            a_t0, r_t0 = tr["aim_t0"][f - 1], tr["ring_t0"][f - 1]
                            if t - r_t0 > GESTURE_SEC:                    # still on the same item: re-draw the ring and tap again
                                r_t0 = t
                                taps.append(t + 0.25)
                        tr["aim_t0"][f] = a_t0
                        tr["ring"][f], tr["ring_t0"][f] = list(box), r_t0
                    elif sty >= 2:                                         # production/choreo.py: cue / emotion pools, reactions
                        from production import choreo
                        nxt = lines[j + 1] if j + 1 < len(lines) else None
                        if t > l["end"] + 0.08 and nxt and nxt["start"] - l["end"] >= choreo.REACT_GAP and t < nxt["start"] - 0.1:
                            p_ = choreo.prof_react(l)                      # a silent beat: he reacts to what he just said
                        else:
                            cyc = choreo.prof_line(l, s, j)
                            p_ = cyc[int(max(0.0, t - l["start"]) / GESTURE_SEC) % len(cyc)]
                    else:
                        cyc = gesture_cycle(l, s, j)
                        p_ = cyc[int(max(0.0, t - l["start"]) / GESTURE_SEC) % len(cyc)]
                else:
                    p_ = gesture_cycle(lines[0], s, 0)[0] if lines else "idle"
            side_mix[f] = mix
            tr["cx"][f], tr["mirror"][f], tr["aim"][f] = cx, mirror, (list(aim) if aim else None)
            if p_ != last_pose:
                last_pose, last_pose_t = p_, t
            tr["pose"][f], pose_t0[f], vis_t0[f] = p_, last_pose_t, vt0
    # camera: a slow push in/out per caption piece and a small punch on every new scene
    lvl = [float(np.mean(lvl[max(0, i - 2):i + 3])) for i in range(nfr)]
    return {"t_pose": tr["pose"], "t_mirror": tr["mirror"], "t_cx": tr["cx"], "t_walk": tr["walk"], "t_aim": tr["aim"],
            "t_aim_t0": tr["aim_t0"], "ring": tr["ring"], "ring_t0": tr["ring_t0"], "side_mix": side_mix, "vis": vis, "lvl": lvl,
            "pose_t0": pose_t0, "vis_t0": vis_t0, "taps": taps, "steps": steps}


WALK_MIRROR = {"R": False, "L": True}           # walk sprites: which way they face (set from the sheet; False = as drawn)


def word_spans_for(scenes: list[dict], voiced: dict, vdir: Path) -> dict:
    """{line text: [(word, start, end), ...]} heard by Whisper, cached next to the voice files."""
    from production import duo, visemes
    out = {}
    for s in scenes:
        for l in s.get("lines", []):
            vk = duo.vkey(l)                                         # = the text for the prof (old cache files still match)
            v = voiced[vk]
            key = hashlib.sha1((l["say"] + "|" + str(v.get("wav", "")) + f"|{v['dur']:.3f}").encode()).hexdigest()[:12]
            f = vdir / f"spans_{key}.json"
            if f.exists():
                out[vk] = [tuple(x) for x in json.loads(f.read_text(encoding="utf-8"))]
                continue
            try:
                sp = visemes.word_spans(v["data"], v["sr"])
            except Exception:
                sp = []
            out[vk] = sp
            if sp and v.get("wav"):
                vdir.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps(sp), encoding="utf-8")
    return out


def cap_hot_track(scenes: list[dict], spans: dict, cap: list[str], nfr: int) -> list:
    """[word index in the caption piece on screen, time that word began] per frame ((-1, 0) = none); production/captions.py."""
    from production import captions, duo
    out = [(-1, 0.0)] * nfr
    for s in scenes:
        for l in s.get("lines", []):
            sp = spans.get(duo.vkey(l)) or []
            n = len(l["say"].split())
            if not sp or not l.get("pieces"):
                continue
            for f in range(max(0, int(l["start"] * FPS)), min(nfr, int((l["start"] + sp[-1][2] + 0.3) * FPS) + 1)):
                wi, a = captions.hot(sp, n, f / FPS - l["start"])
                if wi < 0 or cap[f] not in l["pieces"]:
                    continue
                j = captions.in_piece(wi, l["pieces"].index(cap[f]), l["pieces"])
                if j >= 0:
                    out[f] = (j, l["start"] + a)
    return out


NOD_PX = 7.0                                    # style 2: the head dips this far (px at 1080p) at the start of a stressed word
NOD_SEC = 0.3
NOD_MIN_LETTERS = 7                             # a "stressed" word: a long one (they carry the meaning in these scripts)


def nod_track(scenes: list[dict], spans: dict, nfr: int) -> tuple[list[float], list[float]]:
    """(prof, marie) extra dy per frame: a small dip at the start of every long word each of them says."""
    from production import duo
    prof, marie = [0.0] * nfr, [0.0] * nfr
    for s in scenes:
        for l in s.get("lines", []):
            arr = marie if duo.who(l) == "marie" else prof
            for w, a, _ in spans.get(duo.vkey(l)) or []:
                if len(re.sub(r"[^A-Za-z]", "", w)) < NOD_MIN_LETTERS:
                    continue
                t0 = l["start"] + a
                for f in range(int(t0 * FPS), int((t0 + NOD_SEC) * FPS) + 1):
                    if 0 <= f < nfr:
                        arr[f] = max(arr[f], NOD_PX * math.sin(math.pi * min(1.0, max(0.0, (f / FPS - t0) / NOD_SEC))))
    return prof, marie


def mouth_cues_for(scenes: list[dict], voiced: dict, vdir: Path) -> dict:
    """{line key: [(t0, t1, viseme), ...]} from Rhubarb (style >= 2), cached next to the voice files; {} without Rhubarb."""
    from concurrent.futures import ThreadPoolExecutor
    from production import duo, visemes
    if not visemes.have_rhubarb():
        return {}
    jobs = {}
    for s in scenes:
        for l in s.get("lines", []):
            vk = duo.vkey(l)
            v = voiced[vk]
            key = hashlib.sha1(("rh1|" + l["say"] + "|" + str(v.get("wav", "")) + f"|{v['dur']:.3f}").encode()).hexdigest()[:12]
            jobs[vk] = (v, l["say"], vdir / f"rhubarb_{key}.json")
    with ThreadPoolExecutor(6) as ex:
        res = dict(zip(jobs, ex.map(lambda j: visemes.rhubarb_segments(j[0]["data"], j[0]["sr"], j[1], j[0].get("wav"), j[2]), jobs.values())))
    return {k: v for k, v in res.items() if v}


def chalk_tap(sr: int):
    """A short dry knock: the stick tapping the board."""
    import numpy as np
    n = int(0.09 * sr)
    t = np.arange(n) / sr
    rng = np.random.default_rng(3)
    x = (0.6 * np.sin(2 * np.pi * 1150 * t) + 0.5 * rng.standard_normal(n)) * np.exp(-t * 70)
    return (0.5 * x).astype("float32")


def footstep(sr: int, q: int):
    """A soft shoe step on a wooden floor."""
    import numpy as np
    n = int(0.12 * sr)
    t = np.arange(n) / sr
    rng = np.random.default_rng(10 + q)
    x = (np.sin(2 * np.pi * (95 + 10 * q) * t) + 0.35 * rng.standard_normal(n)) * np.exp(-t * 38)
    return (0.45 * x).astype("float32")


def stage_checks(scenes: list[dict], tk: dict, nfr: int) -> list[dict]:
    """The human's two rules, measured on the per-frame track:
    side_rule: while a line about item X is spoken, the teacher stands on X's side of the panel (pair cards) - wrong for > 0.5 s = fail;
    stick: wherever a stick is drawn, its end lies inside the target box."""
    from production import stage as G
    wrong, miss, aimed = 0.0, 0, 0
    for s in scenes:
        if s["type"] != "pair":
            continue
        for l in s.get("lines", []):
            want = {"x": "L", "y": "R"}.get(l.get("focus"))
            if not want:
                continue
            bad = 0
            for f in range(int((l["start"] + 0.6) * FPS), min(nfr, int(l["end"] * FPS))):
                at = "L" if tk["side_mix"][f] < 0.5 else "R"
                bad += at != want
            wrong = max(wrong, bad / FPS)
    for f in range(nfr):
        a, box = tk["t_aim"][f], tk["ring"][f]
        if a and box:
            aimed += 1
            px_, py_ = G.RING_PAD                                       # on the item = inside its chalk ring
            if not (box[0] - px_ <= a[0] <= box[2] + px_ and box[1] - py_ <= a[1] <= box[3] + py_):
                miss += 1
    return [{"check": "side_rule", "severity": "fail" if wrong > 0.5 else "ok",
             "detail": f"longest time on the wrong side of the card being discussed: {wrong:.2f} s"},
            {"check": "stick_on_target", "severity": "fail" if miss else "ok",
             "detail": f"{aimed} frames with the stick out, {miss} not ending on their item"}]


def camera(t: float, s: dict) -> float:
    """Zoom factor: a 1.04 -> 1.0 punch when a scene starts, then a gentle push that keeps going in and out every GESTURE_SEC for as long as
    the scene lasts (a push tied to caption pieces stopped dead on a long piece: 3.5 s still pictures in the dark-traits build)."""
    ts = t - s["start"]
    z = 1.0 + 0.04 * max(0.0, 1 - ts / 0.35) ** 2
    if GESTURE_SEC != GESTURE_SEC_1 and s["start"] < 0.5:               # style 2 opener: frame 0 starts zoomed in and settles
        z += HOOK_PUNCH * max(0.0, 1 - t / 0.5) ** 2
    k, u = divmod(max(0.0, ts) / GESTURE_SEC, 1.0)
    z += 0.045 * (ease(u) if int(k) % 2 == 0 else 1 - ease(u))
    return z


def life_for(sc: dict, out: Path, log=print) -> tuple[dict, list[str]]:
    """Everyday-scene pictures for the `ex` scenes (1024x576 Z-Image 'life' style, screened Gemini-first). Missing -> the scene shows its
    label only (flagged)."""
    from production import a2_gen as G, niche_a2 as A
    want = [s for s in sc["scenes"] if s["type"] == "ex"]
    if not want:
        return {}, []
    cached = all((A.ART_DIR / f"life_{hashlib.sha1(x['life'].encode()).hexdigest()[:10]}_0.png").exists() for x in want)
    ok = cached or G.require(log, "the long-form drawings")             # every picture cached: no GPU needed; else start ComfyUI
    files = {}
    try:
        for s in want:
            for i in range(A.ART_TRIES):
                dest = A.ART_DIR / f"life_{hashlib.sha1(s['life'].encode()).hexdigest()[:10]}_{i}.png"
                if not ok and not (dest.exists() and dest.stat().st_size > 10_000):
                    break
                try:
                    files.setdefault(s["life"], []).append(G.generate(s["life"], dest, i, size=(1024, 576), style="life"))
                except Exception as e:
                    log(f"  picture failed: {str(e)[:80]}"); break
    finally:
        if ok:
            G.free()
    if not ok and not files:
        return {}, [f"no everyday-scene pictures: {why}"]
    picked, flags = {}, []
    for s in want:
        for c in files.get(s["life"], []):
            v = G.screen_art(c, s["label"], s["life"])
            if v["ok"]:
                dest = out / "img" / f"life_{len(picked):02d}.png"
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(Path(c).read_bytes())
                picked[s["life"]] = str(dest)
                if not v["checked"]:
                    flags.append(f"picture '{s['label']}' not machine-checked, eyeball it")
                break
            log(f"  skipped a picture for '{s['label']}': {v['why']}")
        else:
            flags.append(f"no picture passed for '{s['label']}': label only")
    return picked, flags


# ---- timeline -----------------------------------------------------------------------------------------------------------------------
def default_pose(s: dict, j: int) -> tuple[str, bool]:
    typ = s["type"]
    if typ in ("card", "pair", "table", "diagram"):
        return ("point", False)
    if typ == "myth":
        return ("shrug", False) if j < s.get("flip", 1) else ("point", False)
    if typ == "question":
        return ("shrug", False)
    if typ == "outro":
        return ("wave", False)
    return ("explain", False) if j % 2 == 0 else ("idle", False)


TABLE_K = 1.32                                  # style 2: table text size factor
HOOK_T0 = 0.05                                  # style 2: first word at 0.05 s; the hook picture is complete on frame 0
HOOK_PUNCH = 0.14                               # style 2: the opening frame starts 14 % zoomed in and settles in 0.5 s


def lay_out(sc: dict, voiced: dict) -> tuple[list[dict], float]:
    """Scenes with start/end and lines with start/end/dur on one clock."""
    from production import duo
    t, out = (0.4 if style(sc) < 2 else HOOK_T0), []                 # style 2: the voice starts at once (no dead air at 0.00 s)
    for s in sc["scenes"]:
        s = json.loads(json.dumps(s))
        s["start"] = round(t, 3)
        if s["type"] == "duo":
            t += duo.lead(s)                                  # she walks in / the phone rings
        if s["type"] == "title" and not s.get("lines"):
            t += TITLE_SEC
        else:
            if s["type"] in ("title", "art"):
                t += 0.6                                             # let the picture land before the voice
            for j, l in enumerate(s.get("lines", [])):
                dur = voiced[duo.vkey(l)]["dur"]
                l.update(start=round(t, 3), end=round(t + dur, 3), dur=dur)
                if s["type"] != "duo":
                    l["pose"] = l.get("pose") or default_pose(s, j)[0]
                t += dur + LINE_GAP
            t += SCENE_GAP - LINE_GAP
            if s["type"] == "duo":
                t += duo.tail(s)
            if s["type"] == "art":
                t += 0.5
        s["end"] = round(t, 3)
        out.append(s)
    return out, round(t + 0.6, 3)


def voice_lines(sc: dict, vdir: Path, log=print) -> dict:
    """Voice every distinct line once (cached by text + speed in vdir)."""
    import soundfile as sf
    from commentary import expressive, voice
    from production import duo
    out = {}
    parts = [p for s in sc["scenes"] for l in s.get("lines", []) for p in duo.voice_parts(l)]   # one take per speaker
    if EXPRESSIVE and expressive.available():                       # Chatterbox with emotion; Kokoro for any line it cannot say cleanly
        uniq = {}
        for l in parts:
            uniq.setdefault(expressive.voice_key(l), l)
        got = expressive.synth_lines(list(uniq.values()), vdir, log)
        for say, g in got.items():
            line = uniq.get(say)
            wav = narrator_fast(g["wav"]) if line is not None and expressive.who_of(line) == "prof" else g["wav"]
            data, sr = sf.read(wav, dtype="float32")
            if data.ndim > 1:
                data = data.mean(axis=1)
            out[say] = {"wav": wav, "dur": len(data) / sr, "data": data, "sr": sr, "engine": g["engine"]}
        return duo.finish_voices(sc["scenes"], out)
    for l in parts:
        say, vk = l["say"], expressive.voice_key(l)
        if vk in out:
            continue
        name = expressive.SPEAKERS.get(expressive.who_of(l))
        tag = f"{say}|{SPEED}" + (f"|{name}" if name else "")       # the prof's files keep their old names
        wav = vdir / f"{hashlib.sha1(tag.encode()).hexdigest()[:12]}.wav"
        if not wav.exists():
            voice.synth(say, wav, SPEED, name)
        if name is None:
            wav = Path(narrator_fast(str(wav)))
        data, sr = sf.read(str(wav), dtype="float32")
        out[vk] = {"wav": str(wav), "dur": len(data) / sr, "data": data, "sr": sr}
    return duo.finish_voices(sc["scenes"], out)


def fmt_ts(t: float) -> str:
    t = int(t)
    return f"{t // 60}:{t % 60:02d}" if t < 3600 else f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}"


def chapters_of(scenes: list[dict], intro: str) -> list[dict]:
    ch = [{"t": 0.0, "title": intro}]
    ch += [{"t": s["start"], "title": s["text"]} for s in scenes if s["type"] == "title"]
    return ch


def description(sc: dict, chapters: list[dict], credits: list[str]) -> str:
    lines = [sc.get("hook_line", sc["title"]), ""]
    lines += [f"{fmt_ts(c['t'])} {c['title']}" for c in chapters] + [""]
    lines += ["Sources (read for this video):"] + [f"[{i + 1}] {u}" for i, u in enumerate(sc["sources"])] + [""]
    lines += ["Characters are familiar examples to picture each idea, not diagnoses, and nobody in this video is diagnosed. "
              "This video is education, not medical advice: if you are worried about yourself or someone close, talk to a doctor "
              "or a licensed mental health professional.", ""]
    if sc.get("shorts_line"):
        lines += [sc["shorts_line"], ""]
    lines += ["Credits:"] + credits + ["", "#psychology #whatsthedifference #education"]
    return "\n".join(lines)


def thumbnail(sc: dict, cards: dict, bg: Path, out: Path) -> Path:
    """1280x720: two drawn cards tilted, a VS badge, a 2-3 word chalk hook, the shocked teacher."""
    from PIL import Image, ImageDraw
    im = _img(str(bg)).copy()
    th = sc["thumb"]
    # 2026-12-21 (the human: "make stronger one"): the hook on ONE line clear of the cards, a label plate under each card
    # (thumb label_x / label_y, e.g. HONEST vs MANIPULATOR: green = the fair side, red = the trick)
    cx1, cx2, cy, cw = 860, 1530, 590, 600
    paste_card(im, cards[th["x"].lower()], cx1, cy, cw, tilt=4)
    paste_card(im, cards[th["y"].lower()], cx2, cy + 10, cw, tilt=-4)
    d = ImageDraw.Draw(im)
    d.ellipse([1115, 515, 1275, 675], fill=(200, 40, 40), outline=(255, 255, 255), width=8)
    vs = text_layer("VS", F_HEAD, 84, (255, 255, 255), 200)
    im.paste(vs, (1195 - vs.width // 2, 590 - vs.height // 2), vs)
    for cx, lab, col in ((cx1, th.get("label_x", th["x"]), (40, 150, 70)), (cx2, th.get("label_y", th["y"]), (200, 40, 40))):
        t = text_layer(lab.upper(), F_HEAD, 66, (255, 255, 255), 640)
        x0, y0 = cx - t.width // 2 - 30, 905
        d.rounded_rectangle([x0, y0, x0 + t.width + 60, y0 + t.height + 30], 22, fill=col, outline=(255, 255, 255), width=6)
        im.paste(t, (cx - t.width // 2, y0 + 15), t)
    size = 156
    lay = text_layer(th["text"], F_HEAD, size, YELLOW, 1500, stroke=10)
    while lay.height > size * 1.6 and size > 90:                        # keep the hook on one line
        size -= 8
        lay = text_layer(th["text"], F_HEAD, size, YELLOW, 1500, stroke=10)
    im.paste(lay, (1165 - lay.width // 2, 60), lay)
    from production import teacher2 as T2
    tch = T2.compose("shock", "o")                                      # the full-body teacher, hands on head, mouth "oh"
    k = 980 / tch.height
    tch = tch.resize((round(tch.width * k), 980), Image.LANCZOS)
    im.paste(tch, (250 - tch.width // 2, H - tch.height + 60), tch)
    im.resize((1280, 720), Image.LANCZOS).save(out, quality=92)
    return out


# ---- the build ------------------------------------------------------------------------------------------------------------------------
def _ff(args: list[str], what: str) -> str:
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise SystemExit(f"{what} failed:\n{r.stderr[-800:]}")
    return r.stderr


def stream_secs(path: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", str(path)],
                       capture_output=True, text=True)
    return {s["codec_type"]: float(s.get("duration", 0)) for s in json.loads(r.stdout or "{}").get("streams", [])}


PEAK_MAX = -1.0                                # dBFS true peak left after the loudness fit (QC fails above -0.5)
PEAK_ROOM = 0.6                                # extra dB taken off when a trim is needed: the final audio trim re-encodes once more
BED_SPARE = 30.0                               # s of extra music made, so cutting quiet passages out still leaves enough
HOLE_DB, HOLE_SEC = -45, 0.15                  # quiet passages inside a song are cut down to ~0.2 s (ffmpeg keeps stop_duration + stop_silence)


def bed_without_holes(src: Path, dst: Path, secs: float) -> None:
    """Some songs have quiet passages (a 2 s pause near the end of one track). Landing in a pause between lines, they left real silence
    in the anxiety-stress pilot (QC audio_gap at 9:04). Cut every quiet passage down to about 0.2 s (so the join
    is soft), then trim to length with the usual 3 s fade-out. Long-form only: other niches keep their own bed."""
    _ff(["ffmpeg", "-y", "-i", str(src), "-af",
         f"silenceremove=stop_periods=-1:stop_duration={HOLE_SEC}:stop_threshold={HOLE_DB}dB:stop_silence=0.05:detection=rms,"
         f"atrim=0:{secs:.3f},afade=t=out:st={max(0.0, secs - 3):.3f}:d=3", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(dst)],
        "music bed holes")


END_FADE = 1.5                                 # s: a silence that starts this close to the end is the music's planned fade-out


def end_fade_ok(qc: list[dict], secs: float, voice_end: float) -> list[dict]:
    """The music bed fades out over its last 3 s; when the last word ends early enough, the quietest part of that fade sits under
    the -50 dB silence line (anxiety-stress pilot: 'silence from 584.16 s' in a 585.27 s video). That is the planned ending, not
    music dropping out: such an audio_gap (starting within END_FADE of the end and after the last spoken word) is passed as ok. Any
    other gap still fails. Long-form only; the shared checker is unchanged."""
    out = []
    for i in qc:
        m = re.match(r"silence from ([\d.]+)s", i.get("detail", "")) if i.get("check") == "audio_gap" else None
        if m and float(m[1]) >= max(secs - END_FADE, voice_end):
            i = {**i, "severity": "ok", "detail": i["detail"].replace("(music/voice dropped out)", "(the music's fade-out)")}
        out.append(i)
    return out


DEAD_AIR = 1.6                                 # s: with no music, a pause longer than this is dead air (viewers leave)
INSIDE = 0.25                                  # s: silence this far inside a spoken line is the voice dropping out


def silences(path: Path, db: int = -50, min_sec: float = 0.7) -> list[tuple[float, float]]:
    err = _ff(["ffmpeg", "-i", str(path), "-af", f"silencedetect=n={db}dB:d={min_sec}", "-f", "null", "-"], "silences")
    st = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", err)]
    en = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    return [(a, en[i] if i < len(en) else None) for i, a in enumerate(st)]


def judge_gaps(gaps: list[tuple[float, float | None]], timeline: list[dict], secs: float) -> list[dict]:
    """No music under the voice (2026-12-19), so the pauses between lines are real silence. The shared checker calls every silence
    'music/voice dropped out'. Here a silence fails only when it is (a) inside a spoken line (the voice dropped out) or (b) longer
    than DEAD_AIR mid-video (dead air); a normal pause between lines passes."""
    out = []
    for a, b in gaps:
        b = secs if b is None else b
        hit = next((l for l in timeline if a < l["start"] + l["duration"] - INSIDE and b > l["start"] + INSIDE), None)
        if hit:
            out.append({"check": "audio_gap", "severity": "fail", "detail": f"silence {a:.2f}-{b:.2f}s inside a spoken line "
                        f"(voice dropped out): {hit['text'][:40]!r}"})
        elif b - a > DEAD_AIR and b < secs - END_FADE:
            out.append({"check": "audio_gap", "severity": "fail", "detail": f"dead air {a:.2f}-{b:.2f}s ({b - a:.1f} s, max {DEAD_AIR})"})
        else:
            out.append({"check": "audio_gap", "severity": "ok", "detail": f"pause {a:.2f}-{b:.2f}s between lines (no music)"})
    return out


def quiet_gaps(qc: list[dict], final: Path, timeline: list[dict], secs: float) -> list[dict]:
    return [i for i in qc if i.get("check") != "audio_gap"] + judge_gaps(silences(final), timeline, secs)


def trim_audio(path: Path, secs: float, down_db: float = 0.0) -> None:
    """The music mix and the loudness pass each re-encode AAC, which pads the end (measured +69 ms on an 8.9 min video): cut the audio
    to the exact picture length so the streams end together (one AAC frame, 21 ms, of rounding remains). down_db > 0 also lowers the
    level in the same encode (true-peak fix)."""
    tmp = path.with_name(path.stem + ".trim.mp4")
    af = (f"volume=-{down_db:.2f}dB," if down_db > 0 else "") + f"atrim=0:{secs:.3f}"
    _ff(["ffmpeg", "-y", "-i", str(path), "-map", "0:v", "-map", "0:a", "-c:v", "copy", "-af", af, "-c:a", "aac",
         "-ar", "48000", "-b:a", "192k", "-movflags", "+faststart", str(tmp)], "audio trim")
    tmp.replace(path)


def finish_audio(path: Path, secs: float, loud: dict, tries: int = 3) -> dict:
    """Last audio encode(s): cut to the picture length, and if the true peak is over PEAK_MAX, lower the level IN that same encode and
    measure the result again. Every AAC encode moves a sharp transient's inter-sample peak (anxiety-stress pilot: -1.1 dBFS after a peak
    trim became +0.4 after the length trim), so the file that is measured is the file that is kept. A file already under the limit gets
    exactly one length-trim encode, as before."""
    from production import loudness
    down, total = 0.0, 0.0
    for _ in range(tries):
        if loud["peak"] > PEAK_MAX:
            down = loud["peak"] - PEAK_MAX + PEAK_ROOM
        trim_audio(path, secs, down)
        total += down
        loud = {**loudness.measure(path), "trim": round(total, 2)}
        if loud["peak"] <= PEAK_MAX:
            break
        down = 0.0
    return loud


UHD = (3840, 2160)
ENC_4K = ["-c:v", "hevc_nvenc", "-preset", "p7", "-tune", "hq", "-rc", "vbr", "-cq", "18", "-b:v", "0", "-profile:v", "main",
          "-pix_fmt", "yuv420p", "-tag:v", "hvc1", "-g", str(FPS * 2)]


def make_4k(src: Path, dst: Path) -> Path:
    """The upload copy at 3840x2160: the finished video upscaled once (Lanczos + light sharpening), HEVC, the audio copied as is
    (its loudness was measured on the final encode). YouTube serves 4K uploads with its higher-bitrate codec, which keeps the chalk
    and the line art crisp; the review copy and every QC check stay on the 1080p video."""
    _ff(["ffmpeg", "-y", "-i", str(src), "-vf", f"scale={UHD[0]}:{UHD[1]}:flags=lanczos,unsharp=5:5:0.35:5:5:0.0", *ENC_4K,
         "-c:a", "copy", "-movflags", "+faststart", str(dst)], "4k")
    return dst


STILL_MAX_2 = 2.0                               # style 2: no still picture longer than this (the human: a change every 1.5-2 s)
HOOK_INK = 0.06                                 # style 2: share of frame 0 that must differ from the bare board


def hook_check(video: Path, bg: Path, scenes: list[dict]) -> dict:
    """Frame 0 is not an empty board and the first word comes at once (the human: no dead air at 0.00 s)."""
    import numpy as np
    from PIL import Image
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    f0 = np.frombuffer(raw, "uint8").reshape(H, W, 3).astype("int16")
    b = np.asarray(Image.open(bg).convert("RGB").resize((W, H))).astype("int16")
    changed = float((np.abs(f0 - b).max(-1) > 40).mean())
    first = next((l["start"] for s in scenes for l in s.get("lines", [])), 99.0)
    bad = changed < HOOK_INK or first > 0.25
    return {"check": "hook_frame0", "severity": "fail" if bad else "ok",
            "detail": f"frame 0: {changed:.0%} of the picture is not bare board; first word at {first:.2f} s"}


def pose_check(tk: dict, nfr: int) -> dict:
    """Which of the prof's 64 newer poses (assets/rig/prof) and how many poses in all appear in this video; no talking frame in a
    pose that cannot lip-sync."""
    from production import profpose
    used = {p for p in tk["t_pose"] if p}
    new = set(profpose.new_names())
    bad = sum(1 for f in range(nfr) if tk["t_pose"][f] and tk["vis"][f] != "rest" and not profpose.talks(tk["t_pose"][f]))
    return {"check": "poses", "severity": "fail" if bad else "ok",
            "detail": f"{len(used)} prof poses on screen, {len(used & new)} of the {len(new)} newer ones; {bad} talking frames in a pose "
                      f"that cannot lip-sync", "used": sorted(used), "new_used": sorted(used & new)}


def make(key: str, log=print, workers: int = 6, uhd: bool = True) -> dict:   # 4K always (2026-12-19)
    """Build one long review video from config/niche_a2_long/<key>.json. Returns {'status', 'folder', 'seconds', 'qc', ...}."""
    global GESTURE_SEC
    from production import choreo
    GESTURE_SEC = choreo.CADENCE if style(load_script(key)) >= 2 else GESTURE_SEC_1   # style 2: a visible change every 1.7 s
    import numpy as np
    import soundfile as sf
    from concurrent.futures import ProcessPoolExecutor
    from production import a2_sync, bgm, diffshort as D, duo as DUO, loudness, niche_a2 as A, stage as G
    from qc import inspector
    sc = apply_style(load_script(key))
    rows = A.bank()
    bad = validate_script(sc, rows)
    if bad:
        raise SystemExit("script problems:\n  " + "\n  ".join(bad))
    date = datetime.date.today().isoformat()
    out = resume_dir(key) or BASE / date / key                       # 2026-12-09: an unfinished render (PC off) carries on in its own folder
    if out.parent.name != date:
        log(f"long {key}: resuming the unfinished render in {out}")
    out.mkdir(parents=True, exist_ok=True)
    log(f"long {key}: cards and drawings")
    cards, credits, flags = cards_for(sc, rows, out, log)
    arts, aflags = art_for(sc, out, log)
    flags += aflags
    lifes, lflags = life_for(sc, out, log)
    flags += lflags
    for s in sc["scenes"]:
        if s["type"] == "ex" and s["life"] in lifes:
            s["asset"] = lifes[s["life"]]
    try:
        from review import watcher
        watcher.unload()
    except Exception:
        pass
    for s in sc["scenes"]:                                           # chalk diagrams (manim), drawn once and cached
        if s["type"] == "diagram":
            from production import diagram as DG
            s["dia_dir"] = str(DG.render(s["diagram"], log))
    for s in sc["scenes"]:                                           # a drawing that did not pass -> a chapter-style card with its label
        if s["type"] == "art":
            if s["art"] in arts:
                s["asset"] = arts[s["art"]]
            else:
                s.update(type="title", text=s["label"], kicker="")
    log(f"long {key}: voice")
    voiced = voice_lines(sc, S.WORK / "niche_a2_long" / "voice", log)
    from collections import Counter
    eng = Counter(v.get("engine", "kokoro") for v in voiced.values() if not v.get("derived"))
    log(f"  voice engines: {dict(eng)}")
    if eng.get("kokoro") and len(eng) > 1:
        flags.append(f"voice: {eng['kokoro']} line(s) fell back to Kokoro (Chatterbox take not clean) - listen for the change of tone")
    scenes, total = lay_out(sc, voiced)
    sr = 24000
    # ---- one audio render: voice + effects on the same clock as the pictures
    mix = np.zeros(int((total + 1) * sr), dtype="float32")
    def put(x, t0, g=1.0):
        i = int(t0 * sr)
        if i < len(mix):
            mix[i:i + len(x)] += x[:len(mix) - i] * g
    for s in scenes:
        if s["type"] in ("title", "art", "table"):
            put(D._synth_sfx("whoosh", sr), s["start"], 0.7)
        if s["type"] in ("card", "pair", "diagram"):
            put(D._synth_sfx("pop", sr), s["start"] + 0.05, 0.6)
        if s["type"] == "myth":
            put(D._synth_sfx("hit", sr), s["lines"][min(s.get("flip", 1), len(s["lines"]) - 1)]["start"], 0.5)
        for l in s.get("lines", []):
            v = voiced[DUO.vkey(l)]
            data = v["data"] if v["sr"] == sr else np.interp(np.linspace(0, len(v["data"]) - 1, int(len(v["data"]) * sr / v["sr"])),
                                                              np.arange(len(v["data"])), v["data"]).astype("float32")
            put(data, l["start"])
    # ---- per-frame state (captions timed to the words, mouth from the voice)
    nfr = int(round(total * FPS))
    scene_at, chapter_at, cap = [0] * nfr, [""] * nfr, [""] * nfr
    a2_sync.report.clear()
    chapter, ch_no = "", 0
    bounds = [int(round(s["start"] * FPS)) for s in scenes] + [nfr]
    bounds[0] = 0
    last_pose, last_t0, vis_t0, was_vis = None, 0.0, 0.0, False
    for si, s in enumerate(scenes):
        if s["type"] == "title":
            ch_no += 1
            chapter = f"{ch_no}. {s['text']}"
        full = s["type"] in FULL
        for l in s.get("lines", []):
            v = voiced[DUO.vkey(l)]
            pieces, est = cap_pieces(l["say"], v["dur"])
            l["pieces"], l["cts"] = a2_sync.time_pieces(l["say"], pieces, est, v["data"], v["sr"], v["dur"], numbers=True)
        for f in range(bounds[si], bounds[si + 1]):
            t = f / FPS
            scene_at[f], chapter_at[f] = si, chapter
            cur = None
            for l in s.get("lines", []):
                if t >= l["start"] - 0.05:
                    cur = l
            if cur and t < cur["end"] + 0.25:
                acc = cur["start"]
                txt = cur["pieces"][0]
                for p_, c_ in zip(cur["pieces"], cur["cts"]):
                    if t >= acc - 0.02:
                        txt = p_
                    acc += c_
                cap[f] = txt
    log(f"long {key}: lip-sync (word timing)")
    spans = word_spans_for(scenes, voiced, S.WORK / "niche_a2_long" / "voice")
    cues = mouth_cues_for(scenes, voiced, S.WORK / "niche_a2_long" / "voice") if style(sc) >= 2 else {}
    tk = teacher_track(scenes, voiced, nfr, spans, cues, sty=style(sc))
    if style(sc) >= 2:                                                 # the word being said pops in the caption
        tk["cap_hot"] = cap_hot_track(scenes, spans, cap, nfr)
    if any(s["type"] == "duo" for s in scenes):                       # Marie's bits (only then: other videos' specs are unchanged)
        tk = DUO.track(scenes, voiced, spans, nfr, tk, cues)
        for name, tt, g in tk.pop("sfx"):
            put(DUO.sfx(name, sr), tt, g)
    if style(sc) >= 2:                                                 # blinks (production/eyes.py): the prof and Marie blink apart
        from production import eyes
        tk["blink"] = eyes.blink_track(nfr, FPS, seed=11)
        if tk.get("m_pose"):
            tk["m_blink"] = eyes.blink_track(nfr, FPS, seed=29)
        tk["nod"], m_nod = nod_track(scenes, spans, nfr)
        if tk.get("m_pose"):
            tk["m_nod"] = m_nod
    zoom, zfocus = [1.0] * nfr, [[W / 2, H / 2]] * nfr
    for f in range(nfr):
        s = scenes[scene_at[f]]
        zoom[f] = camera(f / FPS, s)
        a = tk["t_aim"][f]
        zfocus[f] = a if a else ([W / 2, H / 2] if s["type"] in FULL else [sum(G.panel_at(tk["side_mix"][f])[0::2]) / 2, 480])
    cues = []
    if style(sc) >= 2:                                                 # sound effects that fit the words
        from production import sfx_cues
        cues = sfx_cues.plan(scenes, spans, DUO.vkey)
        for c in cues:
            put(sfx_cues.sound(c["sound"], sr), c["t"], sfx_cues.GAIN)
        log(f"  sound cues: {len(cues)} ({', '.join(sorted({c['sound'] for c in cues}))})")
    for tt in tk["taps"]:
        put(chalk_tap(sr), tt, 0.5)
    for tt in tk["steps"]:
        for q in range(4):
            put(footstep(sr, q), tt + 0.1 + q * 0.2, 0.35)
    keys = sorted({w.lower()[:6] for s in scenes for w in [s.get("term"), s.get("x"), s.get("y")] if w} | {k.lower()[:6] for k in sc.get("keys", [])})
    chapters = chapters_of(scenes, sc.get("intro_chapter", "Intro"))
    bg = board(BASE / "board_v2.png")
    from production import finish
    spec = {"scenes": [{k: v for k, v in dict(s, cards=cards).items()} for s in scenes], "total": total, "bg": str(bg), "keys": keys,
            "finish": bool(finish.ENABLED and style(sc) >= 2),
            "blend": style(sc) >= 2,
            "hook": style(sc) >= 2,                                    # opener complete on frame 0 (paint, question)                                   # the prof's mouth keeps his own face (production/profpose.py)
            "chapters": chapters, "scene_at": scene_at, "chapter_at": chapter_at, "cap": cap, "zoom": zoom, "zfocus": zfocus,
            **{k: v for k, v in tk.items() if k not in ("taps", "steps")}}
    sf.write(str(out / "voice.wav"), np.clip(mix, -1, 1), sr)
    spec_path = out / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    # ---- pictures: one silent chunk per scene, identical settings, joined without re-encoding
    log(f"long {key}: rendering {nfr} frames ({total / 60:.1f} min)")
    chunk_dir = out / "chunks"
    chunk_dir.mkdir(exist_ok=True)
    listing = []
    code = code_hash()
    kept = 0
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for si in range(len(scenes)):
            f0, f1 = bounds[si], bounds[si + 1]
            if f1 <= f0:
                continue
            chunk = chunk_dir / f"c{si:03d}.mp4"
            ck = chunk_key(spec, si, f0, f1, nfr, code)
            if chunk_done(chunk, ck):                                  # finished before the PC went off, and nothing in it changed
                listing.append(f"file '{chunk.as_posix()}'")
                kept += 1
                continue
            fdir = out / "frames"
            if fdir.exists():
                for x in fdir.glob("*.jpg"):
                    x.unlink()
            fdir.mkdir(exist_ok=True)
            jobs = [{"spec": str(spec_path), "f0": a, "f1": min(a + 45, f1), "base": f0, "dir": str(fdir)} for a in range(f0, f1, 45)]
            list(ex.map(render_frames, jobs))
            part = chunk.with_name(chunk.stem + ".part.mp4")              # written aside, then renamed: a power cut never leaves half a chunk
            _ff(["ffmpeg", "-y", "-framerate", str(FPS), "-i", str(fdir / "f%05d.jpg"), *ENC, "-an", str(part)], f"chunk {si}")
            os.replace(part, chunk)
            chunk.with_suffix(".key").write_text(ck, encoding="utf-8")
            listing.append(f"file '{chunk.as_posix()}'")
    if kept:
        log(f"  resumed: kept {kept} finished scene(s), rendered {len(listing) - kept}")
    (out / "chunks.txt").write_text("\n".join(listing) + "\n", encoding="utf-8")
    silent = out / "silent.mp4"
    _ff(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(out / "chunks.txt"), "-c", "copy", str(silent)], "concat")
    raw = out / "raw.mp4"
    _ff(["ffmpeg", "-y", "-i", str(silent), "-i", str(out / "voice.wav"), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
         "-ar", "48000", "-ac", "2", "-b:a", "192k", "-t", f"{nfr / FPS:.3f}", str(raw)], "mux")
    final = out / "video.mp4"
    bed = out / "bed.wav"
    bed_raw = out / "bed_raw.wav"
    used = bgm.make_bed(nfr / FPS + BED_SPARE, bed_raw)
    bed_without_holes(bed_raw, bed, nfr / FPS)
    bgm.mix_under(raw, bed, final, gain=MUSIC_GAIN)
    loud = finish_audio(final, nfr / FPS, loudness.fit(final))
    # ---- checks
    timeline = [{"start": l["start"], "duration": l["dur"], "text": l["say"]} for s in scenes for l in s.get("lines", [])]
    qc = end_fade_ok(inspector.qc_final(final, nfr / FPS, f"a2long:{key}", timeline, 1, 1, min_sec=MIN_SEC), nfr / FPS,
                     max(l["start"] + l["duration"] for l in timeline))
    if getattr(S, "NO_MUSIC", False):
        qc = quiet_gaps(qc, final, timeline, nfr / FPS)
    if nfr / FPS > MAX_SEC:
        qc.append({"check": "too_long", "severity": "fail", "detail": f"{nfr / FPS:.0f}s > {MAX_SEC}s"})
    st = stream_secs(final)
    drift = abs(st.get("video", 0) - st.get("audio", 0))
    qc.append({"check": "av_drift", "severity": "fail" if drift >= 0.05 else "ok", "detail": f"audio vs video {drift * 1000:.0f} ms"})
    durs = [s["end"] - s["start"] for s in scenes]
    worst = max(break_gaps(durs, [s["type"] in BREAKS for s in scenes]))
    qc.append({"check": "full_canvas_breaks", "severity": "fail" if worst > MAX_BREAK_GAP else "ok",
               "detail": f"longest stretch without a full-canvas break {worst:.0f} s"})
    from qc import static
    try:
        qc.append(static.check(final, max_still=STILL_MAX_2 if style(sc) >= 2 else static.MAX_STILL))
    except Exception as e:
        qc.append({"check": "static_run", "severity": "warn", "detail": f"could not measure: {str(e)[:80]}"})
    if style(sc) >= 2:
        qc.append(hook_check(final, Path(spec["bg"]), scenes))
        qc.append(pose_check(tk, nfr))
    qc += stage_checks(scenes, tk, nfr)
    qc += DUO.checks(scenes, tk, nfr, nfr / FPS)
    unmatched = sum(1 for x in a2_sync.report if not x["ok"])
    if unmatched:
        flags.append(f"captions: {unmatched} line(s) could not be matched to the voice, timed by estimate: "
                     + " | ".join(repr(x["text"][:60]) for x in a2_sync.report if not x["ok"])[:300])
    words = sum(len(l["say"].split()) for s in scenes for l in s.get("lines", []))
    speech = sum(l["dur"] for s in scenes for l in s.get("lines", []))
    credits += list(bgm.attributions(used))
    fails = [i for i in qc if i.get("severity") == "fail"]
    status = "OK" if not fails else "FAILED QC"
    if uhd:
        log(f"long {key}: 4K upload copy")
        make_4k(final, out / "video_4k.mp4")
    thumb = thumbnail(sc, cards, bg, out / "thumbnail.jpg")
    _contact(out, scenes, final)
    meta = {"key": key, "date": date, "status": status, "seconds": round(nfr / FPS, 2), "title": sc["title"],
            "description": description(sc, chapters, credits), "pinned_comment": sc["pinned_comment"], "category": "Education",
            "tags": sc.get("tags", []), "chapters": [{"t": fmt_ts(c["t"]), "title": c["title"]} for c in chapters],
            "thumbnail": str(thumb), "wpm": round(words / speech * 60) if speech else None, "loudness": loud, "qc": qc,
            "flags": flags, "sfx_cues": cues, "caption_sync": {"lines_split": len(a2_sync.report), "unmatched": unmatched}, "sources": sc["sources"],
            "rows": sc["rows"], "shorts_line": sc.get("shorts_line", "")}
    (out / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    (out / "script.json").write_text(json.dumps({"timeline": timeline}, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "credits.txt").write_text("\n".join(credits), encoding="utf-8")
    for x in (silent, raw, bed, bed_raw, out / "voice.wav", spec_path, out / "chunks.txt"):
        x.unlink(missing_ok=True)
    for x in [*chunk_dir.glob("*.mp4"), *chunk_dir.glob("*.key")]:
        x.unlink()
    for d in (chunk_dir, out / "frames"):
        if d.exists():
            for x in d.glob("*"):
                x.unlink()
            d.rmdir()
    return {"status": status, "folder": str(out), "seconds": meta["seconds"], "qc_fails": [i["detail"] for i in fails], "flags": flags,
            "wpm": meta["wpm"], "chapters": meta["chapters"]}


def _contact(out: Path, scenes: list[dict], video: Path) -> None:
    """contact.jpg: one frame from the middle of every scene, 4 per row at 480x270."""
    from PIL import Image
    shots = []
    for i, s in enumerate(scenes):
        t = (s["start"] + s["end"]) / 2
        f = out / f"_c{i:03d}.jpg"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=480:270", str(f)])
        if f.exists():
            shots.append(f)
    cols = 4
    sheet = Image.new("RGB", (480 * cols, 270 * ((len(shots) + cols - 1) // cols)), "black")
    for i, f in enumerate(shots):
        sheet.paste(Image.open(f), (480 * (i % cols), 270 * (i // cols)))
        f.unlink()
    sheet.save(out / "contact.jpg", quality=85)


def newest_done(key: str) -> Path | None:
    ds = sorted(d for d in BASE.glob(f"*/{key}") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.parent.name) and (d / "video.mp4").exists())
    return ds[-1] if ds else None


ORIGINAL_MUSIC_GAIN = 1.4      # the human, 2026-12-20: "i cant hear the music at all": 0.16 sat ~31 dB under the voice. Measured on a
                               # 30 s clip: 1.4 = the ducked bed ~12 dB under speech, ~-28 dB in the pauses (voice about -19)


def with_music(folder: Path, log=print, gain: float = ORIGINAL_MUSIC_GAIN, kind: str = "tension") -> dict:
    """The same finished video with a quiet ORIGINAL music bed under it (the human, 2026-12-20: "build another one with bgm ... copyright
    free and it won't affect the trend"): `<folder>-music/`. The picture, voice and sound effects are the finished video's own (a fair A/B
    test against the no-music version); the bed is made by code for this video (production/music_gen.py), so no one else owns it and
    Content ID has nothing to match. Mixed like before (ducks under the voice, MUSIC_GAIN), loudness fitted and measured on the last
    encode, QC'd again, 4K copy written."""
    import shutil
    from production import bgm, loudness, music_gen, tension_score
    from qc import inspector
    folder = Path(folder)
    src = folder / "video.mp4"
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    secs = float(meta["seconds"])
    out = folder.with_name(folder.name + "-music")
    out.mkdir(exist_ok=True)
    for f in ("thumbnail.jpg", "contact.jpg", "credits.txt", "script.json"):
        if (folder / f).exists():
            shutil.copy2(folder / f, out / f)
    timeline = json.loads((folder / "script.json").read_text(encoding="utf-8"))["timeline"]
    if kind == "tension":                     # the human, 2026-12-20: the music must command attention: a score that follows the loops
        log(f"long {meta['key']}: tension score (loops, chapters, duo bits)")
        sc = apply_style(load_script(meta["key"]))
        events = tension_score.events_from(sc["scenes"], timeline)
        bed = tension_score.make_bed(secs + 1.0, out / "bed.wav", events)
        meta["music_events"] = {k: sum(1 for e in events if e["kind"] == k) for k in ("open", "close", "chapter", "duo", "resolve")}
    else:
        log(f"long {meta['key']}: original music bed")
        bed = music_gen.make_bed(secs + 1.0, out / "bed.wav", seed=meta["key"])
    final = out / "video.mp4"
    bgm.mix_under(src, bed, final, gain=gain)
    loud = finish_audio(final, secs, loudness.fit(final))
    qc = end_fade_ok(inspector.qc_final(final, secs, f"a2long:{meta['key']}:music", timeline, 1, 1, min_sec=MIN_SEC), secs,
                     max(l["start"] + l["duration"] for l in timeline))
    st = stream_secs(final)
    drift = abs(st.get("video", 0) - st.get("audio", 0))
    qc.append({"check": "av_drift", "severity": "fail" if drift >= 0.05 else "ok", "detail": f"audio vs video {drift * 1000:.0f} ms"})
    keep = [q for q in meta.get("qc", []) if q.get("check") not in {q2.get("check") for q2 in qc}]   # picture checks carry over
    meta.update(qc=keep + qc, loudness=loud, music_gain=gain, music_kind=kind, folder=str(out),
                music=f"original {'tension score' if kind == 'tension' else 'bed'} made by code for this video "
                      f"(production/{'tension_score' if kind == 'tension' else 'music_gen'}.py): no third-party rights, nothing for Content ID to match")
    fails = [q for q in meta["qc"] if q.get("severity") == "fail"]
    meta["status"] = "OK" if not fails else "FAILED QC"
    log(f"long {meta['key']}: 4K upload copy (music)")
    make_4k(final, out / "video_4k.mp4")
    bed.unlink(missing_ok=True)
    (out / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"status": meta["status"], "folder": str(out), "seconds": secs, "qc_fails": [q["detail"] for q in fails], "loudness": loud}
