"""Niche A2: caption timing from what is actually spoken. diffshort's default splits a long line into caption pieces by character count,
which showed the next piece up to 0.8 s late (measured with word timestamps on a built Short). Here each voiced line is heard by a local
faster-whisper model and every caption piece starts with its first spoken word. Used through build_v2(align=...), so other niches keep the
default timing."""
from __future__ import annotations

import difflib
import re

LEAD = 0.08            # show a piece this much before its first word is heard (reads as "in time", never late)
MIN_PIECE = 0.45       # never flash a piece shorter than this
MODEL = "base"         # cached locally (Systran/faster-whisper-base); fast on the GPU, word times are what matters
_model = None
report: list[dict] = []   # one row per line with more than one caption piece: {text, est, aligned, ok}


def _norm(w: str) -> str:
    return re.sub(r"[^a-z0-9']", "", w.lower())


def _load():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        try:
            _model = WhisperModel(MODEL, device="cuda", compute_type="float16")
        except Exception:
            _model = WhisperModel(MODEL, device="cpu", compute_type="int8")
    return _model


def release() -> None:
    """Free the model (and its VRAM) after a build."""
    global _model
    _model = None
    import gc
    gc.collect()


def word_starts(data, sr: int) -> list[tuple[str, float]]:
    import numpy as np
    x = np.asarray(data, dtype="float32")
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != 16000:
        n = int(len(x) * 16000 / sr)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype("float32")
    segs, _ = _load().transcribe(x, language="en", word_timestamps=True, beam_size=1, vad_filter=False)
    return [(_norm(w.word), float(w.start)) for s in segs for w in s.words if _norm(w.word)]


NUMBER_WORDS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}


def boundaries(pieces: list[str], heard: list[tuple[str, float]], numbers: bool = False) -> list[float | None]:
    """Spoken start of the first word of every piece after the first (None where it could not be matched).
    numbers=True (long-form only): a spoken 'one' matches Whisper's '1'."""
    said = [_norm(w) for p in pieces for w in p.split() if _norm(w)]
    if numbers:
        said = [NUMBER_WORDS.get(w, w) for w in said]
    firsts, k = [], 0
    for p in pieces:
        firsts.append(k)
        k += sum(1 for w in p.split() if _norm(w))
    sm = difflib.SequenceMatcher(None, said, [w for w, _ in heard], autojunk=False)
    at = {}
    for a, b, n in sm.get_matching_blocks():
        for i in range(n):
            at[a + i] = heard[b + i][1]
    out = []
    for f in firsts[1:]:
        if f in at:
            out.append(at[f])
            continue
        before = max((i for i in at if i < f), default=None)
        after = min((i for i in at if i > f), default=None)
        if before is not None and after is not None:                       # interpolate between the nearest matched words
            out.append(at[before] + (at[after] - at[before]) * (f - before) / (after - before))
        else:
            out.append(None)
    return out


SNAP_BEFORE, SNAP_AFTER = 0.15, 0.7   # Whisper starts a word that follows a pause too EARLY (it absorbs the pause): measured 0.2-0.5 s on our TTS


def onsets(data, sr: int, floor_db: float = -35.0, min_gap: float = 0.05) -> list[tuple[float, float]]:
    """(time, pause length) wherever speech starts again after a pause of at least min_gap (10 ms frames, level relative to the peak)."""
    import numpy as np
    x = np.asarray(data, dtype="float32")
    if x.ndim > 1:
        x = x.mean(axis=1)
    hop = max(1, sr // 100)
    n = len(x) // hop
    if n < 3:
        return []
    rms = np.sqrt(np.mean(x[:n * hop].reshape(n, hop) ** 2, axis=1)) + 1e-9
    quiet = 20 * np.log10(rms / rms.max()) < floor_db
    out, run = [], 0
    for i, q in enumerate(quiet):
        if q:
            run += 1
        else:
            if run * hop / sr >= min_gap and i > run:          # speech before the pause too: not the clip's leading silence
                out.append((i * hop / sr, run * hop / sr))
            run = 0
    return out


def snap(t: float, ons: list[tuple[float, float]], punct: bool = True) -> float:
    """The piece starts where speech resumes after the LONGEST pause near the heard word. After punctuation the voice always pauses, so any
    pause within SNAP_AFTER counts; elsewhere only a real pause (>= 0.15 s, not a plosive's closure) close behind the word. None: heard time."""
    after, min_gap = (SNAP_AFTER, 0.0) if punct else (0.45, 0.15)
    near = [o for o in ons if t - SNAP_BEFORE <= o[0] <= t + after and o[1] >= min_gap]
    return max(near, key=lambda o: o[1])[0] if near else t


def align(text: str, data, sr: int, dur: float, sizes) -> tuple[list[str], list[float]]:
    """build_v2's `align` hook: the same pieces as caption_plan, timed to the voice."""
    from production import diffshort as D
    pieces, est = D.caption_plan(text, dur, sizes)
    return time_pieces(text, pieces, est, data, sr, dur)


def time_pieces(text: str, pieces: list[str], est: list[float], data, sr: int, dur: float,
                numbers: bool = False) -> tuple[list[str], list[float]]:
    """Time any caption split (e.g. the long-form's wide captions) to the voiced clip; `est` = the fallback seconds per piece."""
    if len(pieces) < 2:
        return pieces, [dur]
    try:
        bs = boundaries(pieces, word_starts(data, sr), numbers)
    except Exception as e:
        report.append({"text": text, "est": est, "aligned": None, "ok": False, "why": str(e)[:80]})
        return pieces, est
    ons = onsets(data, sr) if data is not None else []
    starts, ok = [0.0], True
    for i, b in enumerate(bs):
        t_est = sum(est[:i + 1])
        if b is None:
            ok, b = False, t_est
        else:
            b = max(0.0, snap(b, ons, pieces[i].rstrip().endswith((",", ";", ":", ".", "!", "?"))) - LEAD)
        b = min(max(b, starts[-1] + MIN_PIECE), dur - MIN_PIECE * (len(bs) - i))
        starts.append(b)
    secs = [b - a for a, b in zip(starts, starts[1:] + [dur])]
    report.append({"text": text, "est": [round(x, 2) for x in est], "aligned": [round(x, 2) for x in secs], "ok": ok})
    return pieces, secs
