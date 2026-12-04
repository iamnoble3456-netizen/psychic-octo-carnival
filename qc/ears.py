"""Objective 'ears': transcribe the FINAL mix with local Whisper and compare to the script.
Proves each narrated line is audible and intelligible (music/ducking cannot hide a missing or garbled voice)."""
import re
import subprocess
from pathlib import Path

_WM = None
WARN_WER = 0.35
FAIL_WER = 0.65


def _norm(t: str) -> list[str]:
    return re.sub(r"[^a-z0-9' ]+", " ", t.lower()).split()


def _wer(ref: list[str], hyp: list[str]) -> float:
    if not ref:
        return 0.0
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
            prev, d[j] = d[j], cur
    return d[len(hyp)] / len(ref)


def _miss(ref: list[str], hyp: list[str]) -> float:
    """Fraction of expected words NOT found in order in what Whisper heard (extra words from a neighbouring line are ignored)."""
    if not ref:
        return 0.0
    prev = [0] * (len(hyp) + 1)
    for r in ref:
        cur = [0]
        for j, h in enumerate(hyp, 1):
            cur.append(prev[j - 1] + 1 if r == h else max(prev[j], cur[j - 1]))
        prev = cur
    return 1 - prev[-1] / len(ref)


def transcribe(path: Path, model: str = "small"):
    """Return [(start, end, word)] for the whole file (audio extracted to 16k mono wav first)."""
    global _WM
    from faster_whisper import WhisperModel
    if _WM is None:
        _WM = WhisperModel(model, device="cpu", compute_type="int8")
    wav = path.with_suffix(".ears.wav")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", str(wav)],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("ears: audio extract failed: " + r.stderr[-300:])
    segs, _ = _WM.transcribe(str(wav), word_timestamps=True, vad_filter=False, language="en", beam_size=1)
    words = [(w.start, w.end, w.word) for s in segs for w in (s.words or [])]
    wav.unlink(missing_ok=True)
    return words


def _retry_window(path: Path, a: float, b: float) -> list[str]:
    """Second opinion on one line: transcribe only that slice at temperature 0 (the full-file pass can drop a line at random)."""
    wav = path.with_suffix(".ears_win.wav")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(a, 0):.2f}", "-t", f"{b - a:.2f}", "-i", str(path), "-vn", "-ac", "1",
                        "-ar", "16000", str(wav)], capture_output=True, text=True)
    if r.returncode:
        return []
    segs, _ = _WM.transcribe(str(wav), vad_filter=False, language="en", beam_size=5, temperature=0.0, condition_on_previous_text=False)
    out = _norm(" ".join(s.text for s in segs))
    wav.unlink(missing_ok=True)
    return out


def check(path: Path, timeline: list[dict]) -> list[dict]:
    """timeline: [{start, duration, text}] relative to the file. One issue per bad line."""
    words = transcribe(path)
    issues, worst = [], 0.0
    for l in timeline:
        a, b = l["start"] - 0.6, l["start"] + l["duration"] + 0.6
        hyp = _norm(" ".join(w for s, e, w in words if s >= a and e <= b + 0.3))
        ref = _norm(l["text"])
        w = _miss(ref, hyp)
        if w >= FAIL_WER:  # confirm before failing
            hyp2 = _retry_window(path, a, b)
            if _miss(ref, hyp2) < w:
                hyp, w = hyp2, _miss(ref, hyp2)
        worst = max(worst, w)
        if w >= FAIL_WER:
            issues.append({"check": "voice_unintelligible", "severity": "fail",
                           "detail": f"t={l['start']:.1f}s missing {w:.0%}: said {' '.join(hyp)[:50]!r} expected {l['text'][:50]!r}"})
        elif w >= WARN_WER:
            issues.append({"check": "voice_unclear", "severity": "warn",
                           "detail": f"t={l['start']:.1f}s missing {w:.0%}: {l['text'][:50]!r}"})
    return issues
