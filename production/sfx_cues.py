"""Sound effects that fit the words (long-form, script style >= 2).

"Your heart is racing" -> a heartbeat under the words; "the clock" -> ticking; "typing faster" -> keys. A cue is found from the
spoken line (or forced with the line's "sfx": "<name>", or switched off with "sfx": ""), placed on the matching word's start (Whisper
word times), kept quiet under the voice, at most one per line, and the same sound never twice within REPEAT_SEC. Every sound is made
by code here (no downloads, no licences), so they are the same on every build.
"""
import re

import numpy as np

GAIN = 0.30                      # under the voice (the voice peaks near 1.0)
REPEAT_SEC = 20.0                # the same cue again only after this long
MIN_GAP = 6.0                    # any two cues at least this far apart
SKIP_TYPES = {"quote", "title"}  # a source quote is read clean; chapter cards have their own whoosh
NO_AUTO = {"duo", "outro"}      # Marie's bits have their own sounds; the sign-off stays clean (a line's "sfx" still works)

# (pattern on the spoken line, sound). First match wins, so the specific ones come first.
CUES = [
    (r"\bheart(s)?\b[^.]{0,30}\b(rac\w*|pound\w*|beat\w*|fast\w*|thump\w*)|\b(rac\w*|pound\w*)\b[^.]{0,12}\bheart", "heartbeat"),
    (r"\bheart\s?beat\w*|\bpulse\b", "heartbeat"),
    (r"\bclock\b|\btick\w*\b|\bdeadline\w*\b|\btime is running out\b", "clock"),
    (r"\btyp(e|es|ed|ing)\b|\bkeyboard\b|\bemails?\b", "typing"),
    (r"\b(exam|test|homework|essay)s?\b|\bwrit(e|es|ing)\b", "pencil"),
    (r"\bphone\b|\btext message\b|\bnotification\w*\b|\bbuzz\w*\b", "buzz"),
    (r"\bthunder\w*\b|\bstorm\w*\b", "thunder"),
    (r"\brain\w*\b|\bcloud\w*\b", "rain"),
    (r"\bknock\w*\b|\bdoor\b", "knock"),
    (r"\bbell\b|\bschool\b", "bell"),
    (r"\bspider\w*\b|\binsect\w*\b|\bbugs?\b", "scuttle"),
    (r"\bbreath\w*\b|\bbreathe\b|\bsigh\w*\b|\bwind\b", "breath"),
    (r"\bcoffee\b|\bcaffeine\b|\btea\b|\bcups?\b|\bmug\b", "clink"),
    (r"\bmoney\b|\bpay\w*\b|\bcoins?\b|\bprice\b", "coin"),
    (r"\bidea\b|\beureka\b|\bclick\w* for you\b|\bsuddenly makes sense\b", "sparkle"),
    (r"\b3 a\.?m\.?\b|\bat night\b|\bwide awake\b|\bcan(no|')t sleep\b", "crickets"),
]
_RX = [(re.compile(p, re.I), s) for p, s in CUES]


def _t(sec: float, sr: int):
    return np.arange(int(sr * sec)) / sr


def _fade(x, sr: int, a: float = 0.02, b: float = 0.25):
    n, m = int(a * sr), int(b * sr)
    if n:
        x[:n] *= np.linspace(0, 1, n)
    if m:
        x[-m:] *= np.linspace(1, 0, m)
    return x


def _noise(n: int, seed: int):
    return np.random.default_rng(seed).standard_normal(n)


def _band(x, sr: int, lo: float, hi: float):
    f = np.fft.rfft(x)
    fr = np.fft.rfftfreq(len(x), 1 / sr)
    f[(fr < lo) | (fr > hi)] = 0
    return np.fft.irfft(f, len(x))


def sound(name: str, sr: int) -> np.ndarray:
    """The cue's sound, mono float32, peak about 1."""
    if name == "heartbeat":                                       # lub-dub, speeding up a little: a racing heart
        out = np.zeros(int(sr * 3.0))
        t0 = 0.0
        for k in range(5):
            for dt, a in ((0.0, 1.0), (0.17, 0.7)):
                t = _t(0.16, sr)
                beat = a * np.sin(2 * np.pi * (55 + 25 * np.exp(-t * 30)) * t) * np.exp(-t * 26)
                i = int((t0 + dt) * sr)
                out[i:i + len(beat)] += beat[:len(out) - i]
            t0 += 0.62 - 0.05 * k
        x = out
    elif name == "clock":                                         # tick, tock
        x = np.zeros(int(sr * 3.0))
        for k in range(6):
            t = _t(0.03, sr)
            c = np.sin(2 * np.pi * (2400 if k % 2 == 0 else 1900) * t) * np.exp(-t * 260)
            i = int(k * 0.5 * sr)
            x[i:i + len(c)] += c
    elif name == "typing":                                        # quick key clicks
        rng = np.random.default_rng(5)
        x = np.zeros(int(sr * 1.6))
        t = 0.0
        while t < 1.5:
            n = _t(0.018, sr)
            c = _band(_noise(len(n), int(t * 1000)), sr, 2000, 7000) * np.exp(-n * 300)
            i = int(t * sr)
            x[i:i + len(c)] += c * rng.uniform(0.5, 1.0)
            t += rng.uniform(0.07, 0.16)
    elif name == "pencil":                                        # scribble: scratchy noise in strokes
        n = _t(1.4, sr)
        x = _band(_noise(len(n), 7), sr, 2500, 9000) * (0.5 + 0.5 * np.sign(np.sin(2 * np.pi * 7 * n))) * 0.8
    elif name == "buzz":                                          # phone vibrating twice
        x = np.zeros(int(sr * 1.3))
        for s0 in (0.0, 0.65):
            n = _t(0.42, sr)
            b = np.sign(np.sin(2 * np.pi * 160 * n)) * (0.6 + 0.4 * np.sin(2 * np.pi * 30 * n))
            b = _band(b, sr, 80, 900)
            i = int(s0 * sr)
            x[i:i + len(b)] += b
    elif name == "thunder":
        n = _t(2.6, sr)
        x = _band(_noise(len(n), 11), sr, 25, 220) * np.exp(-n * 1.6) * (1 + 0.5 * np.sin(2 * np.pi * 3 * n))
    elif name == "rain":
        n = _t(3.0, sr)
        x = _band(_noise(len(n), 13), sr, 1200, 8000) * 0.5
        rng = np.random.default_rng(14)
        for _ in range(40):                                       # a few drops on top
            d = _t(0.02, sr)
            i = rng.integers(0, len(x) - len(d))
            x[i:i + len(d)] += np.sin(2 * np.pi * rng.uniform(3000, 5000) * d) * np.exp(-d * 200)
    elif name == "knock":
        x = np.zeros(int(sr * 1.0))
        for k in range(3):
            n = _t(0.09, sr)
            c = _band(_noise(len(n), 20 + k), sr, 80, 900) * np.exp(-n * 45) + 0.6 * np.sin(2 * np.pi * 120 * n) * np.exp(-n * 40)
            i = int(k * 0.22 * sr)
            x[i:i + len(c)] += c
    elif name == "bell":                                          # a small school bell / desk bell
        n = _t(2.0, sr)
        x = sum(a * np.sin(2 * np.pi * f * n) * np.exp(-n * d) for f, a, d in ((1320, 1, 2.5), (2640, 0.4, 4), (3960, 0.2, 6)))
    elif name == "scuttle":                                       # tiny legs running
        rng = np.random.default_rng(30)
        x = np.zeros(int(sr * 1.0))
        t = 0.0
        while t < 0.9:
            n = _t(0.006, sr)
            c = _band(_noise(len(n), int(t * 1e4)), sr, 3000, 9000)
            i = int(t * sr)
            x[i:i + len(c)] += c
            t += rng.uniform(0.015, 0.035)
    elif name == "breath":                                        # a slow breath out
        n = _t(1.8, sr)
        x = _band(_noise(len(n), 40), sr, 300, 2500) * np.sin(np.pi * n / 1.8) ** 2
    elif name == "clink":                                         # cup on a saucer
        n = _t(0.6, sr)
        x = sum(a * np.sin(2 * np.pi * f * n) * np.exp(-n * d) for f, a, d in ((2900, 1, 14), (4350, 0.6, 18), (6100, 0.3, 25)))
    elif name == "coin":
        x = np.zeros(int(sr * 0.7))
        for s0, f in ((0.0, 1975), (0.09, 2637)):
            n = _t(0.5, sr)
            c = np.sin(2 * np.pi * f * n) * np.exp(-n * 9)
            i = int(s0 * sr)
            x[i:i + len(c)] += c[:len(x) - i]
    elif name == "sparkle":                                       # rising little chime: an idea
        x = np.zeros(int(sr * 1.0))
        for k, f in enumerate((1568, 1976, 2349, 3136)):
            n = _t(0.5, sr)
            c = np.sin(2 * np.pi * f * n) * np.exp(-n * 8)
            i = int(k * 0.07 * sr)
            x[i:i + len(c)] += c[:len(x) - i] * 0.7
    elif name == "crickets":                                      # night
        n = _t(2.4, sr)
        chirp = (np.sin(2 * np.pi * 30 * n) > 0.3) * (np.sin(2 * np.pi * 0.9 * n) > -0.2)
        x = np.sin(2 * np.pi * 4500 * n) * chirp * 0.6
    else:
        raise ValueError(f"unknown sound {name!r}")
    x = _fade(np.asarray(x, dtype="float64"), sr)
    return (x / (np.abs(x).max() + 1e-9)).astype("float32")


NAMES = ["heartbeat", "clock", "typing", "pencil", "buzz", "thunder", "rain", "knock", "bell", "scuttle", "breath", "clink", "coin",
         "sparkle", "crickets"]


def match(say: str) -> tuple[str, int] | None:
    """(sound, character offset of the matching words) for a spoken line, or None."""
    for rx, name in _RX:
        m = rx.search(say)
        if m:
            return name, m.start()
    return None


def _word_time(spans: list, say: str, pos: int, line_start: float) -> float:
    """Start time of the word at character `pos` of the line (Whisper spans), else the line start."""
    if not spans:
        return line_start
    nth = len(re.findall(r"\S+", say[:pos]))                     # how many words come before the match
    nth = min(nth, len(spans) - 1)
    return line_start + float(spans[nth][1])


def plan(scenes: list[dict], spans: dict, vkey) -> list[dict]:
    """[{t, sound, word, line}] for the whole video, after the spacing rules."""
    out, last_any, last = [], -1e9, {}
    for s in scenes:
        if s["type"] in SKIP_TYPES:
            continue
        for l in s.get("lines", []):
            forced = l.get("sfx")
            if forced == "":
                continue
            if forced:
                name, pos = forced, 0
            elif s["type"] in NO_AUTO:
                continue
            else:
                m = match(l["say"])
                if not m:
                    continue
                name, pos = m
            t = _word_time(spans.get(vkey(l), []), l["say"], pos, l["start"])
            if not forced and (t - last_any < MIN_GAP or t - last.get(name, -1e9) < REPEAT_SEC):
                continue
            word = (re.findall(r"\S+", l["say"][pos:]) or [""])[0].strip(".,!?")
            out.append({"t": round(t, 2), "sound": name, "word": word, "line": l["say"][:60]})
            last_any, last[name] = t, t
    return out


def problems(sc: dict) -> list[str]:
    bad = []
    for i, s in enumerate(sc.get("scenes", [])):
        for l in s.get("lines", []):
            if l.get("sfx") and l["sfx"] not in NAMES:
                bad.append(f"scene {i + 1}: unknown sfx {l['sfx']!r} (have: {', '.join(NAMES)})")
    return bad
