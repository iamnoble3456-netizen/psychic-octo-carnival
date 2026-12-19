"""'What's the difference' Shorts: white card, two labelled photos, a pointing stick-figure host, bold chunked captions, fast narration.
Format per pair: "This is A. This is B. So what's the difference? A ... While B ..." (~8 s). 6 pairs fill a Short.
Review-only build: writes work/review/<name>/ and never touches the queue. Photos must be licensed (Pexels etc.); credits are written."""
import functools
import json
import re
import subprocess
from pathlib import Path

from commentary import voice
from config import settings as S
from production import bgm
from qc import inspector

W, H = 1080, 1920
FONT = "C:/Windows/Fonts/ariblk.ttf"
SPEED = 1.2
GAP = 0.12
PAIR_GAP = 0.3


def article(word: str) -> str:
    return "an" if word[0].lower() in "aeiou" else "a"


def sentences(p: dict) -> list[dict]:
    a, b = p["a"], p["b"]
    return [dict(text=f"This is {article(a)} {a.lower()}.", show="a", pose="left"),
            dict(text=f"This is {article(b)} {b.lower()}.", show="ab", pose="right"),
            dict(text="So what's the difference?", show="ab", pose="shrug"),
            dict(text=p["fact_a"], show="ab", pose="left"),
            dict(text=p["fact_b"], show="ab", pose="right")]


def chunks(text: str, max_words: int = 4) -> list[str]:
    """Caption pieces of at most max_words, preferring to break after a comma."""
    out, cur = [], []
    for w in text.split():
        cur.append(w)
        if len(cur) >= max_words or w.endswith(","):
            out.append(" ".join(cur)); cur = []
    if cur:
        if out and len(cur) == 1:
            out[-1] += " " + cur[0]
        else:
            out.append(" ".join(cur))
    return out


def chunk_times(parts: list[str], dur: float) -> list[float]:
    """Seconds each caption piece is on screen, proportional to its length, summing to dur."""
    n = [max(len(x), 1) for x in parts]
    return [dur * k / sum(n) for k in n]


def _cover(img, size):
    from PIL import Image
    w, h = img.size
    s = max(size / w, size / h)
    img = img.resize((round(w * s), round(h * s)), Image.LANCZOS)
    x, y = (img.width - size) // 2, (img.height - size) // 2
    return img.crop((x, y, x + size, y + size))


def mascot(pose: str):
    """Our own stick-figure host (2x supersampled), pointing left / right or shrugging."""
    from PIL import Image, ImageDraw
    k = 2
    im = Image.new("RGBA", (600 * k, 760 * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    lw = 9 * k

    def line(pts):
        d.line([(x * k, y * k) for x, y in pts], fill="black", width=lw, joint="curve")
        for x, y in (pts[0], pts[-1]):
            d.ellipse([x * k - lw / 2, y * k - lw / 2, x * k + lw / 2, y * k + lw / 2], fill="black")
    flip = pose == "right"
    X = (lambda x: 600 - x) if flip else (lambda x: x)
    d.ellipse([X(300) * k - 78 * k, 70 * k - 0, X(300) * k + 78 * k, 226 * k], outline="black", width=lw, fill="white")
    # smug face: half-lidded eyes, raised brow, smirk
    for ex in (265, 335):
        d.ellipse([X(ex) * k - 9 * k, 140 * k, X(ex) * k + 9 * k, 158 * k], fill="black")
        line([(X(ex - 18), 134), (X(ex + 18), 134)])
    line([(X(250), 118), (X(290), 112)])
    mx0, mx1 = sorted((X(262), X(352)))
    d.arc([mx0 * k, 170 * k, mx1 * k, 215 * k], 20, 160, fill="black", width=int(lw * 0.8))
    line([(X(300), 226), (X(300), 520)])                                   # body
    line([(X(300), 520), (X(232), 735)]); line([(X(300), 520), (X(368), 735)])   # legs
    for fx in (222, 378):
        d.ellipse([X(fx) * k - 38 * k, 722 * k, X(fx) * k + 38 * k, 756 * k], outline="black", width=int(lw * 0.8), fill="white")
    if pose == "shrug":
        line([(X(300), 280), (X(170), 360), (X(120), 330)]); line([(X(300), 280), (X(430), 360), (X(480), 330)])
        for hx in (112, 488):
            line([(X(hx), 322), (X(hx - 16 if hx < 300 else hx + 16), 296)])
    else:
        line([(X(300), 280), (X(150), 150)])                                # pointing arm (up and away, toward the photo)
        line([(X(150), 150), (X(118), 112)])                                # finger
        line([(X(300), 285), (X(400), 380), (X(468), 352)])                 # open palm
        line([(X(468), 352), (X(486), 322)])
    return im.resize((600, 760), Image.LANCZOS)


def frame(p: dict, show: str, pose: str, caption: str, out: Path, brand: str):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    f_brand, f_lab, f_cap = (ImageFont.truetype(FONT, s) for s in (54, 60, 86))

    def center(text, y, font, x0=0, x1=W):
        tw = d.textlength(text, font=font)
        d.text((x0 + (x1 - x0 - tw) / 2, y), text, font=font, fill="black")
    center(brand, 56, f_brand)
    size = 470
    slots = [(50, "a")] + ([(560, "b")] if show == "ab" else [])
    for x, which in slots:
        center(p[which].upper(), 170, f_lab, x, x + size)
        im.paste(_cover(Image.open(p[which + "_img"]).convert("RGB"), size), (x, 250))
    # caption: wrap to the width, centred in the band under the photos
    words, lines, cur = caption.upper().split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f_cap) > W - 100 and cur:
            lines.append(cur); cur = w
        else:
            cur = t
    lines.append(cur)
    y = 800 + (2 - len(lines)) * 48
    for ln in lines:
        center(ln, y, f_cap); y += 104
    m = mascot(pose)
    im.paste(m, ((W - 600) // 2, 1080), m)
    im.save(out)


def build(name: str, pairs: list[dict], brand: str = "STOP SCROLLING", music_gain: float = 0.3, max_sec: float | None = None) -> dict:
    """pairs: [{a, b, a_img, b_img, fact_a, fact_b, credits:[...]}]. Returns {path, seconds, qc, script}."""
    out = S.WORK / "review" / name
    (out / "frames").mkdir(parents=True, exist_ok=True)
    import numpy as np
    import soundfile as sf
    audio, segs, script, t = [], [], [], 0.0
    sr = 24000
    n = 0
    for pi, p in enumerate(pairs):
        for si, s in enumerate(sentences(p)):
            wav = out / f"v{pi}_{si}.wav"
            dur = voice.synth(s["text"], wav, SPEED)
            data, sr = sf.read(str(wav), dtype="float32")
            parts = chunks(s["text"])
            for part, ct in zip(parts, chunk_times(parts, dur)):
                fp = out / "frames" / f"f{n:04d}.png"
                frame(p, s["show"], s["pose"], part, fp, brand)
                segs.append((fp, ct)); n += 1
            gap = PAIR_GAP if si == 4 else GAP
            audio += [data, np.zeros(int(sr * gap), dtype="float32")]
            segs[-1] = (segs[-1][0], segs[-1][1] + gap)
            script.append({"start": round(t, 2), "duration": round(dur, 2), "text": s["text"]})
            t += dur + gap
    total = t
    if max_sec and total > max_sec:
        raise SystemExit(f"too long: {total:.1f}s > {max_sec}s; use fewer pairs")
    sf.write(str(out / "voice.wav"), np.concatenate(audio), sr)
    lst = out / "frames.txt"
    lst.write_text("".join(f"file '{fp.resolve().as_posix()}'\nduration {d:.3f}\n" for fp, d in segs) + f"file '{segs[-1][0].resolve().as_posix()}'\n", encoding="utf-8")
    silent = out / "silent.mp4"
    r = subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-vf", "fps=30,format=yuv420p", "-c:v", "h264_nvenc",
                        "-preset", "p5", "-cq", "21", "-t", f"{total:.3f}", str(silent)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr[-600:])
    raw = out / "raw.mp4"
    r = subprocess.run(["ffmpeg", "-y", "-i", str(silent), "-i", str(out / "voice.wav"), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
                        "-ar", "48000", "-b:a", "192k", "-shortest", str(raw)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr[-600:])
    final = out / "short.mp4"
    if music_gain and music_gain > 0:
        bed = out / "bed.wav"
        used = bgm.make_bed(total, bed)
        bgm.mix_under(raw, bed, final, gain=music_gain)
    else:
        used = []
        import shutil
        shutil.copyfile(raw, final)
    issues = inspector.qc_final(final, total, f"diff:{name}", script, 1, 1, max_sec=S.SHORT_MAX_SEC)
    credits = [c for p in pairs for c in p.get("credits", [])] + [x for x in bgm.attributions(used)]
    (out / "script.json").write_text(json.dumps({"lines": [s["text"] for s in script], "timeline": script}, indent=1), encoding="utf-8")
    (out / "credits.txt").write_text("\n".join(credits), encoding="utf-8")
    return {"path": str(final), "seconds": round(total, 1), "qc": issues, "script": script}


# ------------------------------------------------------------------ v2: attention-grabbing build (animated, hook, jokes, sfx)
RED, YELLOW = (220, 30, 30), (255, 221, 0)
FPS = 30
KIND_SPEED = {"hook": 1.12, "setup": 1.22, "fact": 1.2, "joke": 1.04, "outro": 1.12}
BELL_SEC = 1.3
# 2026-12-09 (the human): open straight on the point (the voice starts on frame 0, the board and the teacher are already in place, no
# pop-in or fade) and end on ONE short line, no begging, the whole sign-off at most CTA_MAX_SEC. The bell rings under that line.
CTA_MAX_SEC = 5.0                                     # from the first sign-off word to the last frame (QC fails a Short over it)
CTA_HOLD_SEC = 0.6                                    # the board holds after the last word so the video does not cut mid-breath
OUTRO = [("Comment present if you learned something.", "wave")]

# ---- the sign-off call to action. A CTA = {"title": chalk headline on the board, "lines": [[spoken line, icon], ...], "keys": [highlighted words]}.
# Lines may use {a} {b} (the last pair's names) and {n} (how many pairs the video kept, as a word). The icon is what pops up on the board
# while that line is spoken; the last line always asks for the subscribe. Niche A keeps one per video in config/niches.json ("ctas").
NUM_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}
CTA_ICONS = {"bell": None,                                                       # label, pill colour, text colour
             "comment": ("COMMENT", YELLOW, (20, 20, 20)),
             "share": ("SHARE", (245, 245, 235), (20, 20, 20)),
             "replay": ("WATCH AGAIN", (120, 200, 255), (20, 20, 20)),
             "subscribe": ("SUBSCRIBE", RED, "white")}
CTA_KEYS = {"present", "subscribe", "detention", "comment", "comments", "share", "homework"}
DEFAULT_CTA = {"title": "CLASS DISMISSED!", "keys": [], "lines": [[OUTRO[0][0], "comment"]]}


def fill_cta(cta: dict, pair: dict, n: int) -> list[tuple[str, str]]:
    """[(spoken text, icon)] with {a} {b} replaced by the names of `pair` and {n} by the number of pairs in the video."""
    sub = {"a": pair["a"], "b": pair["b"], "n": NUM_WORDS.get(n, str(n))}
    out = []
    for text, icon in cta["lines"]:
        for k, v in sub.items():
            text = text.replace("{" + k + "}", v)
        out.append((text, icon))
    return out


from production.teacher import ease_out_back          # noqa: E402  (shared easing: photo pops, "?" bubble, teacher entrance)
from production import motion                          # noqa: E402  (springs, stagger: skills/frame-review.md)
from production import captions, visemes                # noqa: E402  (the word being said lights up)
HOT_POP = 0.08                                         # that word's tag grows this much and springs back


def timeline_v2(pairs: list[dict], hook: str, speeds=KIND_SPEED, outro: bool = False, cta: dict | None = None) -> list[dict]:
    """Sentences with kind: hook, then per pair setup/setup/setup/fact/fact/joke, then (outro) the bell and the sign-off `cta` (default: the
    classic one). Durations are added by the caller (voice)."""
    out = [dict(text=hook, kind="hook", show="ab", pose="shrug", pair=0)]
    for pi, p in enumerate(pairs):
        ss = sentences(p)
        kinds = ["setup", "setup", "setup", "fact", "fact"]
        for s, k in zip(ss, kinds):
            out.append(dict(s, kind=k, pair=pi))
        out.append(dict(text=p["joke"], kind="joke", show="ab", pose="shrug", pair=pi))
    if outro:
        out += outro_items(pairs, cta)
    return out


def sign_off_sec(lt: list[dict], total: float) -> float:
    """Seconds from the first sign-off item (bell or outro line) to the end of the video; 0 when there is none."""
    t0 = next((s["start"] for s in lt if s["kind"] in ("bell", "outro")), None)
    return 0.0 if t0 is None else round(total - t0, 2)


def outro_items(pairs: list[dict], cta: dict | None = None) -> list[dict]:
    """The sign-off lines of `cta` (default: the classic one). No silent bell beat any more: the bell sound rings under the first line."""
    cta = cta or DEFAULT_CTA
    last = pairs[-1] if pairs else {"a": "", "b": ""}
    out = [dict(text=t, kind="outro", show="", pose="wave", pair=-1, oi=i + 1, icon=ic, title=cta["title"],
                 names=[last["a"], last["b"]], keys=list(cta.get("keys", [])))
            for i, (t, ic) in enumerate(fill_cta(cta, last, len(pairs)))]
    return out


# ---- captions: at most 2 balanced lines, no orphan words, no rapid-fire splits
CAP_W = 990
CAP_SIZES = (84, 78, 72, 68, 64, 60)
HOOK_SIZES = (100, 90, 80, 72, 66, 60)
_WEAK_END = {"A", "AN", "THE", "OF", "TO", "IN", "AND", "OR", "WHILE", "IS", "ARE", "ON", "AT", "WITH", "BUT", "THAT", "THEY", "OUR", "FOR"}


def _font_cached(size: int, _c={}):
    from PIL import ImageFont
    if size not in _c:
        _c[size] = ImageFont.truetype(FONT, size)
    return _c[size]


@functools.lru_cache(maxsize=8192)
def _tw(text: str, size: int) -> float:
    return _font_cached(size).getlength(text)


def _wrap2(text: str, size: int, max_w: float, strict: bool, punct: bool = False) -> list[str] | None:
    words = text.upper().split()
    if not words:
        return [""]
    if _tw(" ".join(words), size) <= max_w:
        return [" ".join(words)]
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        wa, wb = _tw(a, size), _tw(b, size)
        if max(wa, wb) > max_w:
            continue
        weak = words[i - 1].strip(".,!?:;").upper() in _WEAK_END
        lone = i == 1 or i == len(words) - 1
        if strict and (weak or lone):
            continue
        if punct and words[i - 1][-1] not in ",.!?:;":
            continue
        score = max(wa, wb) + (150 if weak else 0) + (120 if lone else 0) - (170 if words[i - 1][-1] in ",.!?:;" else 0)
        if best is None or score < best[0]:
            best = (score, [a, b])
    return best[1] if best else None


def layout(text: str, sizes=CAP_SIZES, max_w: float = CAP_W):
    """(font size, lines) - the largest size at which the text breaks into <= 2 balanced lines with no dangling weak word or lone word;
    falls back to a lenient break only if no size allows a clean one."""
    for strict, punct in ((True, True), (True, False), (False, False)):          # prefer a break at punctuation, then any clean break
        for sz in sizes:
            r = _wrap2(text, sz, max_w, strict, punct)
            if r:
                return sz, r
    return None


def wrap2(text: str, size: int, max_w: float = CAP_W) -> list[str] | None:
    return _wrap2(text, size, max_w, False)


def fit_size(text: str, sizes=CAP_SIZES, min_size: int = 0) -> int | None:
    r = layout(text, tuple(z for z in sizes if z >= min_size))
    return r[0] if r else None


def _split_sentence(sent: str, sizes, total_chars: int, dur: float) -> list[str]:
    """A sentence too long for 2 lines: two (else three) pieces, preferring a comma and pieces that stay on screen >= 1 s."""
    words = sent.split()
    for k in (2, 3):
        best = None
        for cuts in _cuts(len(words), k):
            parts = [" ".join(words[a:b]) for a, b in zip((0,) + cuts, cuts + (len(words),))]
            if any(fit_size(x, sizes) is None for x in parts):
                continue
            lens = [len(x) for x in parts]
            score = (max(lens) - min(lens)) - sum(14 for x in parts[:-1] if x.endswith(","))                 + sum(25 for x in parts if x.split()[-1].strip(".,!?").upper() in _WEAK_END)                 + sum(40 for x in parts if len(x.split()) <= 2) + sum(30 for x in parts if dur * len(x) / total_chars < 1.0)
            if best is None or score < best[0]:
                best = (score, parts)
        if best:
            return best[1]
    return [sent]


def _cuts(n: int, k: int):
    import itertools
    return itertools.combinations(range(1, n), k - 1)


def caption_plan(text: str, dur: float, sizes=CAP_SIZES, min_chunk: float = 1.0) -> tuple[list[str], list[float]]:
    """Caption pieces and the seconds each is shown (sum = dur). Whole text in one piece when it fits two lines; otherwise sentences (long ones
    split in balanced pieces), merged back together while a piece would flash by faster than min_chunk seconds."""
    text = " ".join(text.split())
    if not text:
        return [""], [dur]
    if fit_size(text, sizes, min_size=0):
        return [text], [dur]
    import re
    pieces = []
    for s_ in re.split(r"(?<=[.!?])\s+", text):
        pieces += [s_] if fit_size(s_, sizes) else _split_sentence(s_, sizes, len(text), dur)
    changed = True
    while changed and len(pieces) > 1:
        changed = False
        tot = sum(len(x) for x in pieces)
        for i in range(len(pieces) - 1):
            short = min(len(pieces[i]), len(pieces[i + 1])) / tot * dur < min_chunk
            m = pieces[i] + " " + pieces[i + 1]
            if short and fit_size(m, sizes, min_size=0):
                pieces[i:i + 2] = [m]; changed = True
                break
    tot = sum(len(x) for x in pieces)
    return pieces, [dur * len(x) / tot for x in pieces]


def _ctext(d, text, font, cx, y, fill):
    tw = d.textlength(text, font=font)
    d.text((cx - tw / 2, y), text, font=font, fill=fill)


CHALK, CHALK_YELLOW = (244, 244, 232), (255, 221, 0)
TEACHER_H = 720                    # sprite height; the waist-up figure stands on the bottom edge of the frame
TEACHER_X = 440                    # default centre x (he stands left of centre, like the layout example)
TEACHER_X_FOR = {("point", True): 400, ("point", False): 700, ("wave", False): 540}   # walks toward the card he points at; the waving sign-off is centred


TEACHER_V2 = True                  # Shorts with the long videos' teacher (9 mouths, Rhubarb, blinks, nods, colour finish): approved by the
                                   # human from the sample Shorts on 2026-12-08 (work/samples/teacher2/)


def teacher_x(pose: str, mirror: bool) -> int:
    return TEACHER_X_FOR.get((pose, mirror), TEACHER_X)


BOARD_POSE = "board_glance"        # P20 (the human, 2026-12-19: "you can't be facing front while pointing side by side"): his body turns to
                                   # the board and his finger points up at the card (mirrored for card A) while he talks to the viewer
STICK_X = 540                      # on "stick" lines he stands centred and stays put: the pointer angles up to the card he names


def stick_x(mirror: bool) -> int:
    """Where he stands on a "stick" line: always the centre, whichever card he points at, so he never paces across the board."""
    return STICK_X


def _dashed_round_rect(d, box, r=30, dash=26, gap=16, width=6, fill=(205, 215, 200)):
    """Chalk-dashed rounded rectangle (placeholder frame)."""
    import math
    x0, y0, x1, y1 = box
    pts = []
    def edge(a, b):
        n = max(2, int(math.dist(a, b) / 6))
        return [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]
    def arc(cx, cy, a0):
        return [(cx + r * math.cos(math.radians(a0 + 90 * i / 8)), cy + r * math.sin(math.radians(a0 + 90 * i / 8))) for i in range(9)]
    pts += edge((x0 + r, y0), (x1 - r, y0)) + arc(x1 - r, y0 + r, 270) + edge((x1, y0 + r), (x1, y1 - r)) + arc(x1 - r, y1 - r, 0)
    pts += edge((x1 - r, y1), (x0 + r, y1)) + arc(x0 + r, y1 - r, 90) + edge((x0, y1 - r), (x0, y0 + r)) + arc(x0 + r, y0 + r, 180)
    acc, on, seg = 0.0, True, []
    for a, b in zip(pts, pts[1:]):
        acc += math.dist(a, b)
        if on:
            seg.append((a, b))
        if acc >= (dash if on else gap):
            acc, on = 0.0, not on
    for a, b in seg:
        d.line([a, b], fill=fill, width=width)
CAP_Y = 925                        # top of the caption block on the board
_BG = None


def _classroom():
    global _BG
    if _BG is None:
        from PIL import Image
        f = S.ROOT / "assets" / "classroom_bg.png"
        if not f.exists():
            from production import identity
            identity.build_background()
        _BG = Image.open(f).convert("RGB")
    return _BG.copy()


_IMGS: dict = {}


def _load_img(path: str):
    """Decoded photo, cached per process (a frame needs it 30 times a second)."""
    from PIL import Image
    if path not in _IMGS:
        if len(_IMGS) > 8:
            _IMGS.clear()
        _IMGS[path] = Image.open(path).convert("RGB")
    return _IMGS[path]


def _rounded_photo(path: str, w: int, h: int, r: int = 26, zoom: float = 1.0):
    """Photo cover-cropped to w x h with rounded corners; zoom > 1 pushes in slowly on the centre."""
    from PIL import Image, ImageDraw
    img = _load_img(path)
    s = max(w / img.width, h / img.height) * max(zoom, 1.0)
    img = img.resize((max(w, round(img.width * s)), max(h, round(img.height * s))), Image.BILINEAR if s < 0.6 else Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    img = img.crop((x, y, x + w, y + h))
    m = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w * 2 - 1, h * 2 - 1], radius=r * 2, fill=255)
    return img, m.resize((w, h), Image.LANCZOS)


FOCUS_GROW = 0.25                  # the card being talked about grows by this much (downwards, so its label stays put)
FOCUS_SEC = 0.25
CAP_SHIFT = 105                    # captions drop this far while a card is enlarged


def focus_of(item: dict):
    """Which card a spoken fact is about: 'a' (pointing left), 'b' (pointing right), else None."""
    return (("a" if item["pose"] == "left" else "b") if item["kind"] == "fact" else None)


def focus_weights(focus, prev_focus, age: float) -> dict:
    """Smooth 0..1 weight of each card's enlargement, plus 'cap' for the caption drop. Cards swap focus (A -> B) while the caption stays down."""
    k = min(1.0, max(0.0, age / FOCUS_SEC))
    e = k * k * (3 - 2 * k)
    w = {}
    for side in ("a", "b"):
        w[side] = 1.0 if focus == side and prev_focus == side else e if focus == side else (1 - e) if prev_focus == side else 0.0
    w["cap"] = 1.0 if focus and prev_focus else e if focus else (1 - e) if prev_focus else 0.0
    return w


def _speed_lines(im, cx: int, cy: int, age: float):
    """Yellow burst behind the teacher on shocks: full width, fading in below the captions so no hard edges show."""
    import math
    import numpy as np
    from PIL import Image, ImageDraw
    y0 = 1100
    ov = Image.new("RGBA", (W, 1920 - y0), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    n = 26
    for i in range(0, n, 2):
        a0 = 2 * math.pi * i / n + age * 0.5
        a1 = a0 + math.pi / n
        R = 1800
        od.polygon([(cx, cy - y0), (cx + R * math.cos(a0), cy - y0 + R * math.sin(a0)), (cx + R * math.cos(a1), cy - y0 + R * math.sin(a1))],
                   fill=(255, 221, 0, 120))
    al = np.asarray(ov)[..., 3].astype("float32")
    ramp = np.clip(np.arange(al.shape[0], dtype="float32") / 130.0, 0, 1)[:, None]
    ov.putalpha(Image.fromarray((al * ramp).astype("uint8")))
    im.paste(ov, (0, y0), ov)


PILL_H, PILL_M = 156, 14                 # pill height and the transparent margin of its sticker layer


def _pill_layer(label: str, fill, ink, bell_angle: float | None = None):
    """Sticker for the sign-off: a rounded pill with a white rim, drop shadow and the label (SUBSCRIBE also carries a wiggling bell).
    The bell sits in a fixed slot, so the pill keeps the same size while the bell swings."""
    from PIL import Image, ImageDraw
    from production import teacher
    f = _font_cached(80)
    tw = int(f.getlength(label))
    pad, h, m, slot = 64, PILL_H, PILL_M, 96
    w = tw + 2 * pad + (slot + 20 if bell_angle is not None else 0)
    lay = Image.new("RGBA", (w + 2 * m + 8, h + 2 * m + 12), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lay)
    ld.rounded_rectangle([m + 5, m + 9, m + w + 5, m + h + 9], radius=h // 2, fill=(0, 0, 0, 95))
    ld.rounded_rectangle([m, m, m + w, m + h], radius=h // 2, fill=fill, outline=(255, 255, 255), width=7)
    ld.text((m + pad, m + h // 2 + 3), label, font=f, fill=ink, anchor="lm")
    if bell_angle is not None:
        bell = teacher.bell_image(bell_angle, 104)
        bell = bell.crop(bell.getbbox())
        lay.paste(bell, (m + pad + tw + 20 + (slot - bell.width) // 2, m + (h - bell.height) // 2), bell)
    return lay


def _stamp(im, layer, cx: int, cy: int, scale: float) -> None:
    from PIL import Image
    if scale < 0.05:
        return
    s = layer.resize((max(1, int(layer.width * scale)), max(1, int(layer.height * scale))), Image.LANCZOS)
    im.paste(s, (cx - s.width // 2, cy - s.height // 2), s)


def _halo(im, layer_w: int, cx: int, cy: int, age: float) -> None:
    """Notification pulse: two pill-shaped white rings grow out of the button and fade (drawn behind it, so the label stays clean)."""
    from PIL import Image, ImageDraw
    pw, ph_ = layer_w - 2 * PILL_M - 8, PILL_H
    lay = Image.new("RGBA", (int(pw * 1.45), int(ph_ * 1.9)), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lay)
    for k in (0.0, 0.5):
        ph = ((age / 1.0) + k) % 1.0
        gw, gh = pw * (1 + 0.28 * ph), ph_ * (1 + 0.5 * ph)
        x0, y0 = (lay.width - gw) / 2, (lay.height - gh) / 2
        ld.rounded_rectangle([x0, y0, x0 + gw, y0 + gh], radius=gh / 2, outline=(255, 255, 255, int(210 * (1 - ph) ** 1.5)), width=7)
    im.paste(lay, (cx - lay.width // 2, cy - lay.height // 2), lay)


PLAQUE_TONES = {"red": ((74, 24, 24), (255, 128, 118)),            # board colour, big-word colour: MYTH
                "green": ((24, 54, 40), (140, 235, 150)),           # FACT
                "gold": ((24, 54, 40), CHALK_YELLOW)}               # neutral: the hook


def _plaque(im, a: dict) -> None:
    """Chalk plaque over the wall clock: a small label line and one big word (MYTH in red, FACT in green). `a["plaque"]` = {label, big, tone,
    pop}; with pop the big word stamps in at the start of the item."""
    from PIL import Image, ImageDraw
    pq = a["plaque"]
    board, ink = PLAQUE_TONES.get(pq.get("tone"), PLAQUE_TONES["green"])
    lay = Image.new("RGBA", (600, 172), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lay)
    ld.rounded_rectangle([4, 4, 596, 168], radius=26, fill=board + (255,), outline=(246, 240, 225), width=7)
    ld.text((300, 36), pq["label"], font=_font_cached(34), fill=(214, 224, 206), anchor="mm")
    big = pq["big"]
    size = next((s for s in (84, 72, 64, 56, 48, 44) if ld.textlength(big, font=_font_cached(s)) <= 540), None)
    k = ease_out_back((a["t"] - a["item_t0"]) / 0.3) if pq.get("pop") and a.get("kind") != "hook" else 1.0   # the opening plaque is already up
    grow = 0.55 + 0.45 * min(k, 1.15)
    if size is None and " / " in big:                              # a long pair ("PERSUASION / MANIPULATION"): two lines, never cut off
        top, bot = big.split(" / ", 1)
        top += " /"
        size = next((s for s in (42, 40, 36) if max(ld.textlength(x, font=_font_cached(s)) for x in (top, bot)) <= 520), 36)
        f = _font_cached(max(20, int(size * grow)))
        ld.text((300, 90), top, font=f, fill=ink, anchor="mm")
        ld.text((300, 133), bot, font=f, fill=ink, anchor="mm")
    else:
        size = size or next((s for s in (40, 36, 32, 28) if ld.textlength(big, font=_font_cached(s)) <= 540), 28)
        ld.text((300, 116), big, font=_font_cached(max(24, int(size * grow))), fill=ink, anchor="mm")
    im.paste(lay, (W // 2 - 300, 272), lay)


def _outro_art(im, d, a: dict, t: float):
    """Sign-off on the clean board: this video's chalk headline (pops in with the bell), then the picture that goes with the spoken line:
    the school bell swinging about its handle, or a COMMENT / SHARE / WATCH AGAIN / SUBSCRIBE pill that pops in and pulses."""
    import math
    from PIL import Image, ImageDraw
    from production import teacher
    age = t - a["item_t0"]
    title = a.get("title") or DEFAULT_CTA["title"]
    f_t = next((_font_cached(s) for s in (92, 84, 76, 68, 60, 54) if d.textlength(title, font=_font_cached(s)) <= 960), _font_cached(54))
    tl = Image.new("RGBA", (W, 150), (0, 0, 0, 0))
    ImageDraw.Draw(tl).text((W / 2, 75), title, font=f_t, fill=CHALK_YELLOW, anchor="mm")
    k = ease_out_back(age / 0.3) if a["kind"] == "bell" or (a["kind"] == "outro" and a.get("oi") == 1) else 1.0
    if k < 0.999:
        kk = max(0.2, k)
        s = tl.resize((max(1, int(W * kk)), max(1, int(150 * kk))), Image.LANCZOS)
        tl = Image.new("RGBA", (W, 150), (0, 0, 0, 0)); tl.paste(s, ((W - s.width) // 2, (150 - s.height) // 2))
    im.paste(tl, (0, 478), tl)
    icon = a.get("icon") or "bell"
    if icon == "bell" or icon not in CTA_ICONS:
        ring = max(0.0, 1 - age / BELL_SEC) if a["kind"] == "bell" or a.get("oi") == 1 else 0.0
        ang = 26 * math.sin(2 * math.pi * 6.5 * age) * ring
        b = teacher.bell_image(ang, 300)
        im.paste(b, (W // 2 - b.width // 2, 640 - b.height // 2), b)
        return
    label, fill, ink = CTA_ICONS[icon]
    e = ease_out_back(age / 0.28)
    scale = max(0.3, 0.35 + 0.65 * e) * (1 + 0.025 * math.sin(2 * math.pi * 2.2 * age) * min(1.0, age / 0.5))
    layer = _pill_layer(label, fill, ink, 16 * math.sin(2 * math.pi * 5 * age) if icon == "subscribe" else None)
    if age > 0.3:
        _halo(im, layer.width, W // 2, 770, age - 0.3)
    _stamp(im, layer, W // 2, 770, scale)


def render_frame_v2(a: dict) -> str:
    """One animated frame on the classroom board. `a` = plain dict (picklable): paths, text state and times. Returns the file path."""
    import math
    from PIL import Image, ImageDraw, ImageEnhance, ImageFont
    from production import identity, teacher
    im = _classroom()
    d = ImageDraw.Draw(im)
    f_brand, f_lab, f_vs, f_title = (ImageFont.truetype(FONT, s) for s in (58, 46, 46, 66))
    t = a["t"]
    kind = a["kind"]
    outro_item = kind in ("bell", "outro")
    # brand bar + the format title on the wall
    d.rectangle([0, 0, W, 138], fill=RED)
    _ctext(d, a["brand"], f_brand, W / 2, 36, "white")
    d.rectangle([0, 138, W, 150], fill=YELLOW)
    _ctext(d, a.get("wall") or "WHAT'S THE DIFFERENCE?", f_title, W / 2, 196, (122, 72, 36))
    if a.get("plaque") and not outro_item:
        _plaque(im, a)
    age = t - a["item_t0"]
    TX = a["tx"]
    tcx, tcy = TX, 1340
    if a["pose"] == "shock" and age < 1.6:
        _speed_lines(im, tcx, tcy, age)
        d = ImageDraw.Draw(im)
    names = {a["a"].lower(), a["b"].lower()}
    if kind == "outro":                                        # words the sign-off lights up: the ask itself, this CTA's keys, the names it mentions
        names |= CTA_KEYS | {k.lower() for k in a.get("keys", [])} | {w for n_ in a.get("cta_names", []) for w in n_.lower().split()}
    wts = focus_weights(a.get("focus"), a.get("prev_focus"), age)
    if outro_item:
        _outro_art(im, d, a, t)
    elif a.get("blank"):                                       # a title beat (the hook of a fact video): the board shows no photos yet
        pass
    else:
        sides = []
        for which in ("a", "b"):
            t0 = a["slot_t0"].get(which)
            x0, y0, x1, y1 = identity.SLOTS[which]
            if t0 is None or t < t0:
                if which == "b":                                  # until photo B appears: a chalk frame with a "?" keeps the board balanced
                    _dashed_round_rect(d, (x0 + 6, y0 + 22, x1 - 6, y1 + 10))
                    bob = int(6 * math.sin(2 * math.pi * 1.2 * t))
                    _ctext(d, "?", ImageFont.truetype(FONT, 190), (x0 + x1) // 2, (y0 + y1) // 2 - 95 + 16 + bob, (205, 215, 200))
                continue
            sides.append((wts[which], which, t0, (x0, y0, x1, y1)))
        for w_side, which, t0, (x0, y0, x1, y1) in sorted(sides, key=lambda z: z[:2]):      # the card being discussed is drawn last, on top
            w, h = x1 - x0, y1 - y0
            if which == "b" and a["slot_t0"].get("a") == t0:          # both cards arrive together: B follows A by one stagger step
                t0 += motion.stagger(1)
            pop, alpha = motion.enter(t - t0)                          # spring pop from 0.55 with a 0.1 s fade (no hard first frame)
            if alpha <= 0:
                continue
            grow = 1 + FOCUS_GROW * w_side
            ww, hh = int(w * pop * grow), int(h * pop * grow)
            cx = (x0 + x1) // 2
            top = (y0 + y1) // 2 + 16 - int(h * pop) // 2        # top edge stays put: the card grows downwards
            frame_img, frame_m = _rounded_photo(a[which + "_img"], ww, hh, zoom=1.0 + min(0.10, 0.012 * max(0.0, t - t0)))
            dim = wts["b" if which == "a" else "a"]
            if dim > 0.01:
                frame_img = ImageEnhance.Brightness(frame_img).enhance(1 - 0.4 * dim)      # the other card steps back
            white = Image.new("RGB", (ww + 16, hh + 16), "white")
            wm = Image.new("L", (ww + 16, hh + 16), 0)
            ImageDraw.Draw(wm).rounded_rectangle([0, 0, ww + 15, hh + 15], radius=32, fill=255)
            if alpha < 1:
                wm = wm.point(lambda v: int(v * alpha))
                frame_m = frame_m.point(lambda v: int(v * alpha))
            im.paste(white, (cx - ww // 2 - 8, top - 8), wm)
            im.paste(frame_img, (cx - ww // 2, top), frame_m)
            _ctext(d, a[which].upper(), f_lab, (x0 + x1) // 2, 497, CHALK)
        if a["both"] and a.get("badge", "VS"):
            t0 = a["slot_t0"]["b"]
            k = ease_out_back((t - t0 - 0.1) / 0.3)
            r = max(0.0, k) * (1 - wts["cap"])                    # the VS badge steps aside while a card is enlarged
            if r > 0.35:
                bw, bh = int(118 * r), int(78 * r)
                cx, cy = identity.VS_CENTER[0], 741
                d.rounded_rectangle([cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2], radius=16, fill=(205, 72, 72), outline=(250, 232, 225), width=5)
                if r > 0.8:
                    _ctext(d, a.get("badge", "VS"), f_vs, cx, cy - 27, "white")
    if a.get("v2") and a.get("stick") and a["pose"] == "point" and a.get("host") != "marie" and not outro_item:
        from production import identity, stage, teacher as _T          # a wooden pointer from his raised hand up into the card he names,
        tip = _T.draw2(None, a["pose"], a["vis"], a["mirror"], TX, t, t - a.get("pose_t0", a["item_t0"]), a["walk"], a["lvl"], H,
                       a.get("blink", 0.0), a.get("nod", 0.0))         # drawn UNDER the captions so it never covers a word
        if tip:
            side = "a" if a["mirror"] else "b"
            x0, y0, x1, y1 = identity.SLOTS[side]
            bottom = y0 + 16 + (y1 - y0) * (1 + FOCUS_GROW * wts.get(side, 0.0))     # the card's lower edge (an enlarged card grows down)
            grow = min(1.0, max(0.0, (t - a.get("pose_t0", a["item_t0"])) / 0.22))
            stage.draw_stick(im, tip, ((x0 + x1) / 2, bottom - 4), grow, 0.0)         # the tip touches the card's frame, not a face
            d = ImageDraw.Draw(im)
    # chalk caption on the board
    sizes = HOOK_SIZES if kind == "hook" else CAP_SIZES
    size, lines_s = layout(a["caption"], sizes) or (sizes[-1], [a["caption"].upper()])
    font = _font_cached(size)
    lines = [ln.split() for ln in lines_s]
    lh = int(font.size * 1.2)
    y = CAP_Y + (2 - len(lines)) * lh // 2 - (0 if kind == "hook" else int((1 - ease_out_back((t - a["chunk_t0"]) / 0.14)) * 22))
    if not outro_item and kind != "hook":
        y += int(CAP_SHIFT * wts["cap"])
    wi, later = 0, None
    for ln in lines:
        line = " ".join(ln)
        tw = d.textlength(line, font=font)
        x0 = (W - tw) / 2
        if kind == "joke":
            d.rectangle([x0 - 16, y + 6, x0 + tw + 16, y + lh - 2], fill=YELLOW)
        xx = x0
        for w in ln:
            low = "".join(ch for ch in w.lower() if ch.isalpha())
            hit = low in names or low.rstrip("s") in names or low.rstrip("es") in names
            if kind == "joke":
                col = "black"
            elif kind == "hook" or hit:
                col = CHALK_YELLOW
            else:
                col = CHALK
            if wi == a.get("hot", -1) and kind != "joke":
                later = (xx, y, w)
            else:
                d.text((xx, y), w, font=font, fill=col)
            xx += d.textlength(w + " ", font=font)
            wi += 1
        y += lh
    if later:                                                     # the word being said: dark chalk on a yellow tag that pops
        xx, yy, w = later
        age_w = t - a.get("hot_t0", t)
        k = 1 + HOT_POP * (1 - motion.spring(age_w, freq=3.2, damping=0.5)) if age_w < 0.6 else 1.0
        fk = _font_cached(max(8, int(round(font.size * k))))
        bb = font.getbbox("HG")
        cx, cy = xx + d.textlength(w, font=font) / 2, yy + (bb[1] + bb[3]) / 2
        tw_, hh = d.textlength(w, font=fk), (bb[3] - bb[1]) * k
        pad = 12 * k
        d.rounded_rectangle([cx - tw_ / 2 - pad, cy - hh / 2 - pad * 0.7, cx + tw_ / 2 + pad, cy + hh / 2 + pad * 0.7], radius=14 * k,
                            fill=CHALK_YELLOW)
        bk = fk.getbbox("HG")
        d.text((cx - tw_ / 2, cy - (bk[1] + bk[3]) / 2), w, font=fk, fill=(24, 40, 30))
    # the host: lip-synced sprite standing on the bottom edge, with a small beat
    if a.get("v2"):
        if a.get("host") == "marie":
            from production import marie_host
            marie_host.draw(im, a["pose"], a["vis"], a["mirror"], TX, t, t - a.get("pose_t0", a["item_t0"]), a["walk"], a["lvl"], H,
                            a.get("blink", 0.0), a.get("nod", 0.0))
        else:
            teacher.draw2(im, a["pose"], a["vis"], a["mirror"], TX, t, t - a.get("pose_t0", a["item_t0"]), a["walk"], a["lvl"], H,
                          a.get("blink", 0.0), a.get("nod", 0.0))
            if a.get("marie"):
                from production import short_duo
                short_duo.draw(im, a["marie"], H, t)
    else:
        teacher.draw(im, a["pose"], a["mouth"], a["mirror"], TX, t, age, a["walk"], a["lvl"], TEACHER_H, H)
    if a["pose"] == "shrug":                                     # "?" pops beside his head
        k = ease_out_back(age / 0.25)
        r = int(70 * max(0.0, k))
        if r > 10:
            bx, by = TX + 330, 1250
            d.ellipse([bx - r, by - r, bx + r, by + r], fill="white", outline="black", width=6)
            _ctext(d, "?", ImageFont.truetype(FONT, int(r * 1.5)), bx, by - int(r * 0.85), "black")
    d.rectangle([0, H - 16, int(W * a["progress"]), H], fill=RED)
    if a.get("v2"):                                              # the colour finish the human chose (production/finish.py)
        from production import finish
        if finish.ENABLED:
            im = finish.apply(im)
    im.save(a["out"], quality=90)
    return a["out"]


SHORT_CHOREO = True        # 2026-12-08: the prof's poses follow the words (production/choreo.py), a change every 1.7 s, as in the long videos
KIND_EMO = {"hook": "excited", "setup": "curious", "fact": "calm", "joke": "warm", "outro": "warm"}


def short_pose(cur: dict, lt: list[dict], t: float, pose: str, mirror: bool) -> tuple[str, bool]:
    """His pose at t in a Short. A line that points at a photo keeps pointing on every other beat (the photo stays the subject);
    a hook / joke opens with the shock; other beats come from the words (choreo.prof_line, lip-sync poses only); a pause of
    REACT_GAP or more after a line gets a reaction to it (choreo.prof_react)."""
    from production import choreo, profpose
    if not SHORT_CHOREO or cur["kind"] == "bell" or cur.get("stick"):   # a "stick" line points at its card the whole time
        return pose, mirror
    start, end = cur["start"], cur["end"]
    line = {"say": cur["text"], "emotion": KIND_EMO.get(cur["kind"])}
    if t > end + 0.08:
        nxt = next((x for x in lt if x["start"] > start), None)
        if nxt and nxt["start"] - end >= choreo.REACT_GAP and t < nxt["start"] - 0.1:
            return choreo.prof_react(line), mirror
        t = end
    k = int(max(0.0, t - start) / choreo.CADENCE)
    if pose == "point":
        if k % 2 == 0:
            return pose, mirror
        k //= 2
    if pose == "shock" and t - start < 0.6:
        return pose, mirror
    first = [pose] if pose not in ("idle", "shock", "point") and profpose.talks(pose) else []
    seq = first + [p for p in choreo.prof_line(line, {"type": "outro" if cur["kind"] == "outro" else cur["kind"]}, int(start * 10))
                   if p not in first]
    return seq[k % len(seq)], mirror


def _marie_voice(text: str, wav: Path, out: Path) -> float:
    """Marie's line for a Short: her Chatterbox voice (the long videos' clone of Kokoro bf_emma), else Kokoro bf_emma. 24 kHz mono."""
    import numpy as np
    import soundfile as sf
    from commentary import expressive
    try:
        if expressive.available():
            got = expressive.synth_lines([{"who": "marie", "say": text, "emotion": "warm"}], out / "marie_voice", log=lambda *a: None)
            data, sr = sf.read(next(iter(got.values()))["wav"], dtype="float32")
            if data.ndim > 1:
                data = data.mean(axis=1)
            if sr != 24000:
                n = int(len(data) * 24000 / sr)
                data = np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data).astype("float32")
            sf.write(str(wav), data, 24000)
            return len(data) / 24000
    except Exception:
        pass
    return voice.synth(text, wav, 1.08, "bf_emma")


def _synth_sfx(kind: str, sr: int):
    import numpy as np
    n = lambda s: np.arange(int(sr * s)) / sr
    if kind == "pop":
        t = n(0.09); f = 500 + 900 * t / 0.09
        return (np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 45)).astype("float32") * 0.5
    if kind == "whoosh":
        t = n(0.3); rng = np.random.default_rng(3)
        x = rng.standard_normal(len(t)).astype("float32")
        x = np.convolve(x, np.ones(6) / 6, mode="same")        # darker noise
        return (x * np.sin(np.pi * t / 0.3) ** 2).astype("float32") * 0.3
    if kind == "hit":
        t = n(0.35)
        return (np.sin(2 * np.pi * 70 * t) * np.exp(-t * 9)).astype("float32") * 0.9
    raise ValueError(kind)


def _load_wav_file(path: str, sr: int):
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"], capture_output=True)
    return np.frombuffer(r.stdout, dtype="float32").copy()


def build_v2(name: str, pairs: list[dict], hook: str, brand: str = "STOP SCROLLING", music_gain: float = 0.3, max_sec: float = 57.5,
             out_dir: Path | None = None, cta: dict | None = None, timeline=None, wall: str | None = None, speeds: dict | None = None,
             badge: str | None = "VS", align=None, hot_words: bool = True, teacher_v2: bool | None = None,
             marie: str | None = None, host: str | None = None) -> dict:
    """Animated, hook-first version: red/yellow brand frame, pop-in photos, VS badge, keyword colours, bouncing host, progress bar, a roast
    line after every pair with a rimshot, and light sound effects. Drops pairs from the end until it fits max_sec. `cta` = this video's own
    sign-off (see fill_cta); its lines are re-written for the pairs that were kept (the {n} and the names). `timeline(pairs, hook, cta)` swaps
    in another video shape (it must return the items of timeline_v2, ending with outro_items); `wall` = the title on the classroom wall;
    `speeds` = voice speed per kind (default KIND_SPEED; a serious video talks slower); `badge` = the text between the photos (None = none).
    Optional item keys for custom timelines: raw_pose (use `pose` as given, no shock on hooks/jokes), plaque ({label, big, tone, pop}: the chalk
    plaque on the wall), show "" on a hook (no photos), card / sfx (a sound with the item).
    `align(text, data, sr, dur, sizes) -> (pieces, seconds)` = optional caption timing from the voiced clip itself (e.g. word timestamps);
    None = caption_plan's estimate from character counts (the default, unchanged).
    `marie` = Dr. Marie Curie-ous, brief (production/short_duo.py): "pop" = a silent sceptical pop-in over the item flagged
    `marie: "pop"` (Myth or fact), "tag" = a dry one-line tag of hers after the sign-off on about one Short in two, only if it fits
    max_sec without dropping a pair. None = the prof alone.
    `host="marie"` = Marie is the MAIN host of the whole Short (production/marie_host.py): she is drawn full-height instead of the
    teacher, every line is voiced with her Chatterbox/bf_emma voice, poses follow choreo.marie_line, and the brief pop/tag is off."""
    import numpy as np
    import soundfile as sf
    from concurrent.futures import ProcessPoolExecutor
    out = Path(out_dir) if out_dir else S.WORK / "review" / name
    fdir = out / "frames"
    if fdir.exists():
        for f in fdir.glob("*.jpg"):
            f.unlink()
    fdir.mkdir(parents=True, exist_ok=True)
    sr = 24000
    from production import teacher
    teacher.prerender()
    spoken: dict = {}

    def voice_all(tl_):
        """Voice every sentence once (same text + kind = same take), so re-writing the sign-off for fewer pairs only voices what changed."""
        for s in tl_:
            if s["kind"] == "bell":
                s["dur"], s["data"] = BELL_SEC, np.zeros(int(BELL_SEC * sr), dtype="float32")
                continue
            who = "marie" if host == "marie" else s.get("who")
            key = (s["text"], s["kind"], who)
            if key not in spoken:
                wav = out / f"v{len(spoken):03d}.wav"
                if who == "marie":
                    dur = _marie_voice(s["text"], wav, out)
                else:
                    dur = voice.synth(s["text"], wav, (speeds or KIND_SPEED)[s["kind"]])
                spoken[key] = (dur, sf.read(str(wav), dtype="float32")[0])
            s["dur"], s["data"] = spoken[key]
    # lay out on the clock; the joke gets a longer beat before it so it lands
    def lay(items):
        t, out_l = 0.0, []
        for s in items:
            pre = 0.35 if s["kind"] == "joke" else 0.0 if s["kind"] == "hook" else 0.15 if s["kind"] == "outro" and s["oi"] == 1 else 0.0
            s = dict(s, start=round(t + pre, 3))
            post = 0.75 if s["kind"] == "joke" else 0.2 if s["kind"] == "hook" else 0.15 if s["kind"] == "bell" else 0.12
            s["end"] = round(s["start"] + s["dur"], 3)
            s["next"] = round(s["end"] + post, 3)
            t = s["next"]; out_l.append(s)
        if out_l and out_l[-1]["kind"] in ("outro", "bell"):
            t = round(out_l[-1]["end"] + CTA_HOLD_SEC, 3)
        return out_l, t
    keep = len(pairs)
    while True:
        tl = timeline(pairs[:keep], hook, cta) if timeline else timeline_v2(pairs[:keep], hook, outro=True, cta=cta)
        voice_all(tl)
        lt, total = lay(tl)
        if total <= max_sec or keep <= 1:
            break
        keep -= 1
    used_pairs = pairs[:keep]
    from production import short_duo
    mplan = []
    if host == "marie":
        marie = None                                                   # she is the host: no brief pop-in / tag beside the prof
    if marie == "tag" and short_duo.want_tag(name):
        last = [x for x in tl if x["kind"] == "outro"][-1]
        tag = dict(text=short_duo.pick_tag(name), kind="outro", who="marie", show="", pose="idle", pair=-1, oi=last.get("oi", 0),
                   icon=last.get("icon"), title=last.get("title"), hold=True)
        voice_all([tag])
        lt2, total2 = lay(tl + [tag])
        if total2 <= max_sec and sign_off_sec(lt2, total2) <= CTA_MAX_SEC:    # never at the cost of a pair, never past the sign-off cap
            tl, lt, total = tl + [tag], lt2, total2
            tg = lt[-1]
            tg["hold_t0"] = lt[-2]["start"]                            # the sign-off picture stays as it is (no new pop)
            mplan.append({"kind": "tag", "t0": tg["start"] - 0.45, "t1": total, "say": tg["text"], "say_t0": tg["start"],
                          "say_t1": tg["end"]})
    if marie == "pop":
        it = next((x for x in lt if x.get("marie") == "pop"), None)
        if it:
            t0, t1 = short_duo.pop_window(it)
            mplan.append({"kind": "pop", "t0": t0, "t1": t1})
    # audio: voice + synthesized pops/whooshes + rimshot
    mix = np.zeros(int((total + 1.5) * sr), dtype="float32")

    def put(x, t0, g=1.0):
        i = int(t0 * sr)
        if i < 0:                                              # a sound that would start before frame 0 (the Short opens on frame 0): drop its head
            x, i = x[-i:], 0
        mix[i:i + len(x)] += (x[:max(0, len(mix) - i)] * g)
    rim = _load_wav_file(str(S.ROOT / "work/audio/sfx/Baddum-Tish-Comedy-Rimshots-classic-rim-shot-wav-271208.mp3"), sr)
    rim = rim[:int(1.3 * sr)] * 0.35
    bell = _load_wav_file(str(S.ROOT / "work/audio/sfx/School-bell-wav-378394.mp3"), sr)[:int(1.8 * sr)]
    bell = bell * np.linspace(1, 0, len(bell)) ** 0.6 * 0.5     # trimmed, fades out
    slot0 = {}
    for s in lt:
        put(s["data"], s["start"])
        if s["kind"] == "hook":
            put(_synth_sfx("hit", sr), s["start"])                                    # no entrance whoosh: he is already there
        elif s["kind"] == "setup" and s["text"].startswith("This is"):
            first = not any(x for x in lt if x["pair"] == s["pair"] and x["kind"] == "setup" and x["start"] < s["start"])
            put(_synth_sfx("whoosh", sr), s["start"] - 0.12) if first else None
            put(_synth_sfx("pop", sr), s["start"] + 0.02, 0.8)
        elif s["kind"] == "joke":
            put(rim, s["end"] + 0.05)
        elif s["kind"] == "bell" or (s["kind"] == "outro" and s.get("oi") == 1 and s.get("who") != "marie"):
            put(bell, s["start"] - (0.0 if s["kind"] == "bell" else 0.15), 0.6 if s["kind"] == "outro" else 1.0)   # the bell rings under the line
        elif s["kind"] == "outro" and s.get("icon") in CTA_ICONS and CTA_ICONS[s["icon"]] and not s.get("hold"):
            put(_synth_sfx("pop", sr), s["start"] + 0.02, 0.8)                         # the COMMENT / SUBSCRIBE pill pops onto the board
        if s.get("card"):
            put(_synth_sfx("whoosh", sr), max(0.0, s["start"] - 0.12)); put(_synth_sfx("pop", sr), s["start"] + 0.02, 0.8)      # a photo pops in
        if s.get("sfx") in ("pop", "whoosh", "hit"):
            put(_synth_sfx(s["sfx"], sr), s["start"], 0.7)                                # e.g. the low thud when a myth is corrected
    for c in mplan:
        put(_synth_sfx("whoosh", sr), max(0.0, c["t0"] - 0.05), 0.6)                    # Marie slides in
    sf.write(str(out / "voice.wav"), np.clip(mix, -1, 1), sr)
    # lip-sync: mouth state per video frame from each sentence's voice loudness
    nfr = int(total * FPS)
    mouth = ["closed"] * (nfr + 1)
    lvl = [0.0] * (nfr + 1)
    for s in lt:
        if s["kind"] == "bell":
            continue
        f0, nf = int(s["start"] * FPS), int(s["dur"] * FPS)
        lv = teacher.levels(s["data"], sr, nf, FPS)
        for k, m in enumerate(teacher.mouth_states(lv)):
            if f0 + k <= nfr:
                mouth[f0 + k] = m
                lvl[f0 + k] = lv[k]
    lvl = [float(np.mean(lvl[max(0, i - 2):i + 3])) for i in range(len(lvl))]      # smoothed: the head bob should breathe, not jitter
    v2 = TEACHER_V2 if teacher_v2 is None else teacher_v2
    vis, blink, nod = ["rest"] * (nfr + 1), [0.0] * (nfr + 1), [0.0] * (nfr + 1)
    if v2:                                                           # 9 mouths timed by Rhubarb (Whisper word timing if it fails)
        from production import eyes
        for i, s in enumerate(lt):
            if s["kind"] == "bell":
                continue
            f0, nf = int(s["start"] * FPS), int(s["dur"] * FPS)
            try:
                s["spans"] = visemes.word_spans(s["data"], sr)
            except Exception:
                s["spans"] = []
            segs = visemes.rhubarb_segments(s["data"], sr, text=s["text"], cache=out / f"rhubarb_{i:03d}.json")
            for k, v in enumerate(visemes.frames(s["spans"], teacher.levels(s["data"], sr, nf, FPS), FPS, segs=segs or None)):
                if f0 + k <= nfr:
                    vis[f0 + k] = v
            for w, a_, _ in s["spans"]:                               # a small nod on every long word (as in the long videos)
                if len(re.sub(r"[^A-Za-z]", "", w)) >= 7:
                    t0 = s["start"] + a_
                    for f in range(int(t0 * FPS), int((t0 + 0.3) * FPS) + 1):
                        if 0 <= f <= nfr:
                            nod[f] = max(nod[f], 7.0 * np.sin(np.pi * min(1.0, max(0.0, (f / FPS - t0) / 0.3))))
        blink = eyes.blink_track(nfr + 1, FPS, seed=11)
        for s in lt:                                                 # the joke's caption keeps no word highlight, as before
            if s["kind"] == "joke":
                s["spans"] = []
    # per-frame jobs
    def pose_of(item):
        if host == "marie":
            from production import marie_host
            return (item["pose"], False) if item.get("raw_pose") else marie_host.pose_for(item["kind"], item["pose"])
        return (item["pose"], False) if item.get("raw_pose") else teacher.pose_for(item["kind"], item["pose"])
    jobs, n = [], 0
    last_pose = [None, 0.0]
    for fi in range(nfr):
        t = fi / FPS
        cur = next((s for s in reversed(lt) if s["start"] <= t), lt[0])   # in a pause the previous sentence stays on screen
        p = used_pairs[max(cur["pair"], 0)]
        pose, mirror = pose_of(cur)
        base_pose, base_mirror = pose, mirror                          # where he stands comes from the line's own pose
        if v2:
            if host == "marie":
                from production import marie_host
                pose, mirror = marie_host.short_pose(cur, lt, t, pose, mirror)
            else:
                pose, mirror = short_pose(cur, lt, t, pose, mirror)
                r_ = short_duo.prof_reacts(t, mplan)
                if r_:
                    pose, mirror = r_, False
                if cur.get("stick") and pose == "point":
                    pose = BOARD_POSE                                  # body turned to the board, finger on the card, face to the viewer
        if (pose, mirror) != last_pose[0]:
            last_pose[:] = [(pose, mirror), t]
        mst = short_duo.state(t, mplan, vis[fi] if cur.get("who") == "marie" and t < cur["end"] else "rest") if (v2 and mplan) else None
        outro_item = cur["kind"] in ("bell", "outro")
        # caption chunk at t
        if "plan" not in cur:
            sizes = HOOK_SIZES if cur["kind"] == "hook" else CAP_SIZES
            cur["plan"] = (align(cur["text"], cur["data"], sr, cur["dur"], sizes) if align and cur["kind"] != "bell"
                           else caption_plan(cur["text"], cur["dur"], sizes))
        parts, cts = cur["plan"]
        if hot_words and "spans" not in cur:                              # the word being said lights up (production/captions.py)
            try:
                cur["spans"] = visemes.word_spans(cur["data"], sr) if cur["kind"] not in ("bell", "joke") else []
            except Exception:
                cur["spans"] = []
        acc, ci = cur["start"], 0
        for j, ct in enumerate(cts):
            if t >= acc:
                ci = j; c0 = acc
            acc += ct
        c0 = cur["start"] + sum(cts[:ci])
        hw, ht0 = -1, 0.0
        if hot_words and cur.get("spans") and t < cur["end"]:
            wi, a_ = captions.hot(cur["spans"], len(cur["text"].split()), t - cur["start"])
            hw, ht0 = captions.in_piece(wi, ci, parts) if len(" ".join(parts).split()) == len(cur["text"].split()) else -1, cur["start"] + a_
        pair_items = [s for s in lt if s["pair"] == cur["pair"] and s["kind"] in ("setup", "fact", "joke")]
        sa = pair_items[0]["start"] if pair_items else 0.0
        sb = next((x["start"] for x in pair_items if x["show"] == "ab"), pair_items[1]["start"] if len(pair_items) > 1 else 0.0)   # photo B pops in with the first item that shows both
        if outro_item:
            slot_t0, show = {}, ""
        elif cur["kind"] == "hook" and cur["show"] == "":
            slot_t0, show = {}, ""                                          # a title beat: no photos yet
        elif cur["kind"] == "hook":
            slot_t0, show = {"a": -2.0, "b": -2.0}, "ab"                  # photos already in place on frame 0 (no pop, no fade)
        else:
            slot_t0 = {"a": sa, "b": sb if cur["show"] == "ab" or t >= sb else None}
            show = cur["show"]
            if show == "a":
                slot_t0["b"] = None
        ii = next(i for i, x in enumerate(lt) if x is cur)
        if host == "marie":
            from production import marie_host as MH
            tgt = MH.host_x(base_pose, base_mirror)
            prv = MH.host_x(*pose_of(lt[ii - 1])) if ii > 0 else tgt
        else:
            tgt = stick_x(base_mirror) if cur.get("stick") and base_pose == "point" else teacher_x(base_pose, base_mirror)
            pv = lt[ii - 1] if ii > 0 else None
            prv = (stick_x(pose_of(pv)[1]) if pv.get("stick") and pose_of(pv)[0] == "point" else teacher_x(*pose_of(pv))) if pv else tgt
        k = min(1.0, max(0.0, (t - cur["start"]) / 0.22))
        tx = round(prv + (tgt - prv) * k * k * (3 - 2 * k))                  # smoothstep walk between positions
        walk = k if prv != tgt else 1.0
        # host=marie: she lip-syncs every line; otherwise who=marie is the silent pop/tag and her mouth stays closed
        vis_ok = t < cur["end"] and (host == "marie" or cur.get("who") != "marie")
        jobs.append(dict(t=t, tx=tx, walk=walk, lvl=lvl[fi], brand=brand, a=p["a"], b=p["b"], a_img=p["a_img"], b_img=p["b_img"], slot_t0=slot_t0, both=(show == "ab"),
                         kind=cur["kind"], caption=parts[ci], chunk_t0=c0, hot=hw, hot_t0=ht0, pose=pose, mirror=mirror, progress=t / total,
                         focus=focus_of(cur), prev_focus=focus_of(lt[ii - 1]) if ii > 0 else None,
                         item_t0=cur.get("hold_t0", cur["start"]), oi=cur.get("oi", 0), mouth=mouth[fi] if t < cur["end"] else "closed",
                         v2=v2, vis=vis[fi] if vis_ok else "rest", blink=blink[fi], nod=nod[fi],
                         pose_t0=last_pose[1], marie=mst, host=host,
                         title=cur.get("title"), icon=cur.get("icon"), keys=cur.get("keys", []), cta_names=cur.get("names", []),
                         wall=wall, plaque=cur.get("plaque"), blank=(show == "" and not outro_item), badge=badge, stick=bool(cur.get("stick")),
                         out=str(fdir / f"f{fi:05d}.jpg")))
    with ProcessPoolExecutor(max_workers=6) as ex:
        list(ex.map(render_frame_v2, jobs, chunksize=25))
    silent = out / "silent.mp4"
    r = subprocess.run(["ffmpeg", "-y", "-framerate", str(FPS), "-i", str(fdir / "f%05d.jpg"), "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "21",
                        "-pix_fmt", "yuv420p", str(silent)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr[-600:])
    raw = out / "raw.mp4"
    r = subprocess.run(["ffmpeg", "-y", "-i", str(silent), "-i", str(out / "voice.wav"), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
                        "-ar", "48000", "-b:a", "192k", "-t", f"{total:.3f}", str(raw)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr[-600:])
    final = out / "short.mp4"
    no_music = not (music_gain and music_gain > 0)
    if not no_music:
        bed = out / "bed.wav"
        used = bgm.make_bed(total, bed)
        bgm.mix_under(raw, bed, final, gain=music_gain)
    else:                                                             # no BGM: voice-only mux, same loudness finish
        used = []
        import shutil
        shutil.copyfile(raw, final)
    from production import loudness
    loud = loudness.fit(final)                                        # Shorts play at about -14 LUFS; mix_under leaves them near -17
    timeline = [{"start": s["start"], "duration": s["dur"], "text": s["text"]} for s in lt]
    issues = inspector.qc_final(final, total, f"diff2:{name}", timeline, 1, 1, max_sec=max(S.SHORT_MAX_SEC, max_sec))
    if no_music:
        # no bed fills the tail: silence after the last spoken word is the ending, not a dropout
        voice_end = max((s["start"] + s["duration"] for s in timeline), default=0.0)
        for i in issues:
            m = re.match(r"silence from ([\d.]+)s", i.get("detail", "")) if i.get("check") == "audio_gap" else None
            if m and float(m[1]) >= min(voice_end, total - 1.5):
                i["severity"] = "ok"
                i["detail"] = i["detail"].replace("(music/voice dropped out)", "(ends after the voice; no BGM)")
    so = sign_off_sec(lt, total)
    if so > CTA_MAX_SEC:
        issues.append({"check": "sign_off_too_long", "severity": "fail", "detail": f"sign-off {so:.1f} s > {CTA_MAX_SEC} s"})
    if lt and lt[0]["start"] > 0.05:
        issues.append({"check": "slow_open", "severity": "fail", "detail": f"first word at {lt[0]['start']:.2f} s (must start on frame 0)"})
    credits = [c for p in used_pairs for c in p.get("credits", [])] + list(bgm.attributions(used))
    (out / "script.json").write_text(json.dumps({"lines": [s["text"] for s in lt], "timeline": timeline, "pairs_used": keep}, indent=1), encoding="utf-8")
    (out / "credits.txt").write_text("\n".join(credits), encoding="utf-8")
    sign_off = {"title": next((s["title"] for s in lt if s["kind"] in ("bell", "outro")), ""), "seconds": sign_off_sec(lt, total), "lines": [s["text"] for s in lt if s["kind"] == "outro" and s.get("who") != "marie"]}
    marie_used = [{k: v for k, v in c.items() if k in ("kind", "t0", "t1", "say")} for c in mplan]
    return {"path": str(final), "seconds": round(total, 1), "qc": issues, "pairs_used": keep, "script": timeline, "loudness": loud, "cta": sign_off,
            "marie": marie_used}
