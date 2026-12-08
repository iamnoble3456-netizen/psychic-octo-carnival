"""Write-task creation, Piper TTS and the timing guard."""
import json
import subprocess
import sys
from pathlib import Path

from config import settings as S
from db import store
from ingestion.common import probe_duration

VOICE = S.WORK / "voices" / "en_US-ryan-high.onnx"
MAX_WORDS = 16


def make_write_task(clip_id: int, previous_summary: str = "") -> Path:
    c = store.conn()
    clip = c.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
    ar = S.TASKS_DONE / f"{clip_id:04d}_analyze" / "result.json"
    if clip["state"] != "ANALYZED" or not ar.exists():
        raise SystemExit(f"clip {clip_id} must be ANALYZED (is {clip['state']})")
    analysis = json.loads(ar.read_text(encoding="utf-8"))
    cut = analysis["best_cut"]
    tdir = S.TASKS_PENDING / f"{clip_id:04d}_write"
    tdir.mkdir(parents=True, exist_ok=True)
    task = {
        "type": "write", "clip_id": clip_id, "skill": "skills/write-comedy.md",
        "analysis": analysis, "cut_length": round(cut["end"] - cut["start"], 2),
        "previous_clips_summary": previous_summary,
        "style_rules": "rules/comedy_style.md",
        "write_result_to": str(S.TASKS_DONE / f"{clip_id:04d}_write" / "result.json"),
        "result_format": {"lines": [{"kind": "setup|reaction|closing", "text": "string", "start": "seconds from cut start"}]},
    }
    (tdir / "task.json").write_text(json.dumps(task, indent=2), encoding="utf-8")
    return tdir


_KOKORO = None


def _synth_kokoro(text: str, out: Path, speed: float | None = None, voice_name: str | None = None):
    """Local Kokoro-82M (ONNX). Natural prosody; used when settings.VOICE_BACKEND == 'kokoro'."""
    global _KOKORO
    import soundfile as sf
    from kokoro_onnx import Kokoro
    if _KOKORO is None:
        kd = S.WORK / "voices" / "kokoro"
        _KOKORO = Kokoro(str(kd / "kokoro-v1.0.onnx"), str(kd / "voices-v1.0.bin"))
    samples, sr = _KOKORO.create(text, voice=voice_name or S.KOKORO_VOICE, speed=speed or S.KOKORO_SPEED, lang="en-us")
    sf.write(str(out), samples, sr)


def synth(text: str, out: Path, speed: float | None = None, voice_name: str | None = None) -> float:
    """voice_name: a Kokoro voice for a second character (None = the channel voice). Piper has one voice only."""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    if S.VOICE_BACKEND == "kokoro":
        try:
            _synth_kokoro(text, out, speed, voice_name)
        except Exception as e:  # fall back to Piper rather than lose the line
            store.agent_inbox("tts_fallback", f"kokoro failed ({e}); using piper for {text[:40]!r}")
            out.unlink(missing_ok=True)
        else:
            d = probe_duration(out)
            if d < 0.3:
                raise RuntimeError(f"TTS produced near-empty audio for: {text!r}")
            return d
    r = subprocess.run([sys.executable, "-m", "piper", "-m", str(VOICE), "-f", str(out), "--", text],
                       capture_output=True, text=True)
    if r.returncode or not out.exists():
        raise RuntimeError(r.stderr[-300:])
    d = probe_duration(out)
    if d < 0.3:
        raise RuntimeError(f"TTS produced near-empty audio for: {text!r}")
    return d


def _heard_ok(text: str, wav: Path) -> bool:
    from qc import ears
    words = ears.transcribe(wav, model="base")
    return ears._miss(ears._norm(text), ears._norm(" ".join(w for _, _, w in words))) < 0.5


def _ensure_intelligible(text, wav, d, start, nxt, sp):
    if _heard_ok(text, wav):
        return d
    for alt in (S.KOKORO_SPEED - 0.1, S.KOKORO_SPEED + 0.1, 1.0, 1.2):
        d2 = synth(text, wav, alt)
        if start + d2 <= nxt - 0.15 and _heard_ok(text, wav):
            return d2
    d = synth(text, wav, sp)  # nothing helped: keep the original and let QC/ears report it
    return d


def voice_lines(lines: list, vdir: Path, cut_len: float, windows=()) -> tuple[list, list[str]]:
    """Synthesize each line into vdir/line{i}.wav and enforce timing. Returns (lines_with_durations, problems)."""
    lines = sorted(lines, key=lambda l: l["start"])
    problems = []
    for i, ln in enumerate(lines):
        words = len(ln["text"].split())
        if words > MAX_WORDS:
            problems.append(f"line {i} ({ln['kind']}) has {words} words (max {MAX_WORDS}): shorten it")
        nxt = lines[i + 1]["start"] if i + 1 < len(lines) else cut_len
        sp = S.KOKORO_SPEED_KIND.get(ln.get("kind", ""), S.KOKORO_SPEED)
        d = synth(ln["text"], vdir / f"line{i}.wav", sp)
        while S.VOICE_BACKEND == "kokoro" and ln["start"] + d > nxt - 0.15 and sp < 1.35:  # speak a bit faster before giving up
            sp = round(sp + 0.08, 2)
            d = synth(ln["text"], vdir / f"line{i}.wav", sp)
        if S.VOICE_BACKEND == "kokoro":  # Whisper listens to the line; garbled -> try other speeds
            d = _ensure_intelligible(ln["text"], vdir / f"line{i}.wav", d, ln["start"], nxt, sp)
        ln["duration"] = round(d, 2)
        end = ln["start"] + d
        if end > nxt - 0.15:
            problems.append(f"line {i} ({ln['kind']}) speaks {d:.1f}s from {ln['start']}s, overruns next slot at {nxt:.1f}s")
        for w in windows:
            if ln["start"] < w[1] and end > w[0]:
                problems.append(f"line {i} overlaps preserved original audio window {w}")
    (vdir / "voiced.json").write_text(json.dumps({"lines": lines}, indent=2), encoding="utf-8")
    return lines, problems


def voice_clip(clip_id: int) -> list[str]:
    """Synthesize every line of a clip, enforce timing. Returns problems (empty = VOICED)."""
    rp = S.TASKS_DONE / f"{clip_id:04d}_write" / "result.json"
    res = json.loads(rp.read_text(encoding="utf-8"))
    ar = json.loads((S.TASKS_DONE / f"{clip_id:04d}_analyze" / "result.json").read_text(encoding="utf-8"))
    cut = ar["best_cut"]
    cut_len = cut["end"] - cut["start"]
    windows = [[w[0] - cut["start"], w[1] - cut["start"]] for w in ar["preserve_audio_windows"]]
    vdir = S.WORK / "render" / f"{clip_id:04d}"
    lines, problems = voice_lines(res["lines"], vdir, cut_len, windows)
    from production import sfx
    cues, sfx_problems = sfx.resolve(res.get("sfx", []), cut_len, lines)
    problems += sfx_problems
    (vdir / "voiced.json").write_text(json.dumps({"clip_id": clip_id, "lines": lines, "sfx": cues}, indent=2), encoding="utf-8")
    (vdir / "voiced_orig.json").unlink(missing_ok=True)   # fresh voicing: the tight-edit baseline is the new file
    c = store.conn()
    if problems:
        for p in problems:
            store.agent_inbox("timing", p, clip_id=clip_id)
    else:
        store.set_state(c, clip_id, "VOICED")
    return problems
