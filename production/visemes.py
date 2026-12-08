"""Lip-sync: which of the 9 mouths (teacher2.VISEMES) to show on every video frame of a voiced line.
The words and their times come from faster-whisper (the same model as production/a2_sync.py); each word's sounds come from Kokoro's own
espeak phonemizer; each sound maps to a mouth (Preston Blair style); vowels get twice the time of consonants inside the word's span.
Loudness gates it: when the voice is quiet the mouth rests, so pauses and breaths close it. Every shape is held >= 2 frames (no flicker),
except M/B/P which always shows for at least one frame (lips must meet on those).

Rhubarb Lip Sync (tools/rhubarb/, MIT) reads the voice recording itself (plus the known line text) and gives exact mouth cues; scripts
of style >= 2 use it (rhubarb_segments), the Whisper timing above stays the fallback and keeps old videos identical."""
import json
import re
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np

VOWELS = set("aeiouæɑɐɒɔəɛɜɚɪʊʌʏyøœɘɵɤɯ")
# multi-char first, then single sounds
MAP = [
    ("aɪ", "a"), ("aʊ", "a"), ("eɪ", "e"), ("oʊ", "o"), ("ɔɪ", "o"), ("tʃ", "ee"), ("dʒ", "ee"),
    ("m", "mbp"), ("b", "mbp"), ("p", "mbp"),
    ("f", "fv"), ("v", "fv"),
    ("l", "l"), ("θ", "l"), ("ð", "l"),
    ("w", "u"), ("u", "u"), ("ʊ", "u"), ("ɹ", "u"), ("r", "u"),
    ("o", "o"), ("ɔ", "o"), ("ɒ", "o"),
    ("a", "a"), ("ɑ", "a"), ("æ", "a"), ("ʌ", "a"), ("ɐ", "a"),
    ("ɛ", "e"), ("e", "e"), ("ə", "e"), ("ɜ", "e"), ("ɚ", "e"),
    ("i", "ee"), ("ɪ", "ee"), ("j", "ee"), ("s", "ee"), ("z", "ee"), ("ʃ", "ee"), ("ʒ", "ee"),
    ("t", "ee"), ("d", "ee"), ("n", "ee"), ("k", "e"), ("ɡ", "e"), ("g", "e"), ("ŋ", "e"), ("h", "e"), ("ʔ", "rest"),
]
SKIP = set("ˈˌːˑ.-, ")

ROOT = Path(__file__).resolve().parent.parent
RHUBARB = ROOT / "tools" / "rhubarb" / "Rhubarb-Lip-Sync-1.14.0-Windows" / "rhubarb.exe"
# Rhubarb's Preston Blair shapes -> our 9 mouths, one to one (checked by eye on both characters, 2026-12-07)
RHUBARB_MAP = {"A": "mbp",   # closed lips: M, B, P
               "B": "ee",    # clenched teeth: K, S, T, EE
               "C": "e",     # open: EH, AE
               "D": "a",     # wide open: AA
               "E": "o",     # rounded: AO, ER
               "F": "u",     # puckered: OO, W
               "G": "fv",    # upper teeth on the lower lip: F, V
               "H": "l",     # tongue up: L
               "X": "rest"}  # silence


@lru_cache(maxsize=1)
def _tok():
    from kokoro_onnx.tokenizer import Tokenizer
    return Tokenizer()


@lru_cache(maxsize=4096)
def sounds(word: str) -> tuple[tuple[str, bool], ...]:
    """(viseme, is_vowel) per sound of one word."""
    w = re.sub(r"[^A-Za-z']", "", word)
    if not w:
        return ()
    try:
        ph = _tok().phonemize(w, "en-us")
    except Exception:
        ph = w.lower()
    out, i = [], 0
    while i < len(ph):
        if ph[i] in SKIP:
            i += 1
            continue
        for k, v in MAP:
            if ph.startswith(k, i):
                out.append((v, any(c in VOWELS for c in k)))
                i += len(k)
                break
        else:
            i += 1
    return tuple(out)


def word_spans(data, sr: int) -> list[tuple[str, float, float]]:
    """(word, start, end) seconds as heard by faster-whisper."""
    from production import a2_sync
    x = np.asarray(data, dtype="float32")
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != 16000:
        n = int(len(x) * 16000 / sr)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype("float32")
    segs, _ = a2_sync._load().transcribe(x, language="en", word_timestamps=True, beam_size=1, vad_filter=False)
    return [(w.word.strip(), float(w.start), float(w.end)) for s in segs for w in s.words if w.word.strip()]


def timeline(spans: list[tuple[str, float, float]]) -> list[tuple[float, float, str]]:
    """(t0, t1, viseme) segments for the words."""
    seg = []
    for w, a, b in spans:
        ss = sounds(w)
        if not ss or b <= a:
            continue
        wts = [2.0 if v else 1.0 for _, v in ss]
        tot = sum(wts)
        t = a
        for (vis, _), wt in zip(ss, wts):
            d = (b - a) * wt / tot
            seg.append((t, t + d, vis))
            t += d
    return seg


def frames(spans, levels: list[float], fps: int = 30, quiet: float = 0.10, segs=None) -> list[str]:
    """Viseme per frame for one line (len(levels) frames). segs: ready (t0, t1, viseme) cues (Rhubarb) instead of the word spans."""
    n = len(levels)
    seg = list(segs) if segs else timeline(spans)
    out = ["rest"] * n
    j = 0
    for f in range(n):
        t = (f + 0.5) / fps
        while j < len(seg) and seg[j][1] < t:
            j += 1
        if j < len(seg) and seg[j][0] <= t:
            out[f] = seg[j][2]
        # mbp shorter than a frame still shows once
    for a, b, v in seg:
        if v == "mbp":
            f = min(n - 1, max(0, int(round((a + b) / 2 * fps))))
            out[f] = "mbp"
    for f in range(n):                                   # quiet voice -> mouth rests (pauses, breaths), but keep closed-lip shapes
        if levels[f] < quiet and out[f] not in ("mbp",):
            out[f] = "rest"
    return smooth(out)


def smooth(v: list[str], hold: int = 2) -> list[str]:
    """Every shape stays at least `hold` frames (mbp may be a single frame)."""
    out = list(v)
    i = 0
    while i < len(out):
        j = i
        while j < len(out) and out[j] == out[i]:
            j += 1
        if j - i < hold and out[i] != "mbp" and i > 0:
            for k in range(i, j):
                out[k] = out[i - 1]
        i = j
    return out


def from_loudness(levels: list[float]) -> list[str]:
    """Fallback when no words could be heard: open shapes follow loudness."""
    out = []
    for v in levels:
        out.append("a" if v > 0.75 else "e" if v > 0.45 else "ee" if v > 0.2 else "rest")
    return smooth(out)


def have_rhubarb() -> bool:
    return RHUBARB.exists()


def rhubarb_segments(data, sr: int, text: str = "", wav: str | None = None, cache: Path | None = None) -> list[tuple[float, float, str]]:
    """(t0, t1, viseme) cues read from the recording by Rhubarb (the line text helps it). Cached in `cache` (a .json path) if given.
    Returns [] when Rhubarb is missing or fails, so callers fall back to the Whisper timing."""
    if cache is not None and Path(cache).exists():
        return [tuple(x) for x in json.loads(Path(cache).read_text(encoding="utf-8"))]
    if not have_rhubarb():
        return []
    with tempfile.TemporaryDirectory() as td:
        src = Path(wav) if wav and Path(wav).exists() else None
        if src is None:
            import soundfile as sf
            src = Path(td) / "line.wav"
            sf.write(str(src), np.asarray(data, dtype="float32"), sr, subtype="PCM_16")
        out = Path(td) / "cues.json"
        cmd = [str(RHUBARB), "--quiet", "-f", "json", "--extendedShapes", "GHX", "-o", str(out)]
        if text.strip():
            dlg = Path(td) / "dialog.txt"
            dlg.write_text(text, encoding="utf-8")
            cmd += ["-d", str(dlg)]
        r = subprocess.run(cmd + [str(src)], capture_output=True, text=True)
        if r.returncode != 0 or not out.exists():
            return []
        cues = json.loads(out.read_text(encoding="utf-8")).get("mouthCues", [])
    seg = [(float(c["start"]), float(c["end"]), RHUBARB_MAP.get(c["value"], "rest")) for c in cues if c["end"] > c["start"]]
    if cache is not None and seg:
        Path(cache).parent.mkdir(parents=True, exist_ok=True)
        Path(cache).write_text(json.dumps(seg), encoding="utf-8")
    return seg
