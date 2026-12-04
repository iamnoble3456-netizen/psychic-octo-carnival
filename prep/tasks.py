"""Prep a clip (frames, contact sheet, transcript, loudness peaks) and emit an `analyze` task for any agent."""
import json
import re
import subprocess
from pathlib import Path

from config import settings as S
from db import store

_WM = None

ANALYZE_SCHEMA = {
    "type": "object",
    "required": ["clip_id", "summary", "category", "events", "funny_score", "safety", "preserve_audio_windows", "best_cut"],
    "properties": {
        "clip_id": {"type": "integer"},
        "summary": {"type": "string"},
        "category": {"type": "string", "description": "animal|fail|reaction|stock-gag|archival|other"},
        "events": {"type": "array", "items": {"required": ["t", "what", "confidence"],
                   "properties": {"t": "seconds", "what": "string", "confidence": "0-1"}}},
        "funny_score": {"type": "number", "description": "0-10"},
        "safety": {"required": ["ok", "flags"], "properties": {"ok": "bool", "flags": "list of: injury|danger|humiliation|watermark|minor-identifiable|other"}},
        "preserve_audio_windows": {"type": "array", "description": "[[start,end],...] seconds where original audio must not be ducked"},
        "best_cut": {"required": ["start", "end"], "description": "10-25s window (or whole clip if shorter)"},
    },
}


def _run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def loudness_peaks(path: Path, top=5):
    r = _run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-",
              "-f", "null", "-"])
    peaks, t = [], 0.0
    for line in r.stdout.splitlines():
        m = re.search(r"pts_time:([\d.]+)", line)
        if m:
            t = float(m.group(1))
        m = re.search(r"RMS_level=(-?[\d.]+)", line)
        if m:
            peaks.append((float(m.group(1)), t))
    peaks = [p for p in peaks if p[0] > -200]
    return [{"t": round(t, 2), "rms_db": db} for db, t in sorted(peaks, reverse=True)[:top]]


def motion_profile(path: Path, fps=6):
    """Mean frame-difference per time step (visual action level). Returns [(t, level)]."""
    r = _run(["ffmpeg", "-hide_banner", "-i", str(path), "-vf",
              f"fps={fps},scale=160:-2,format=gray,tblend=all_mode=difference,signalstats,"
              "metadata=print:key=lavfi.signalstats.YAVG:file=-", "-an", "-f", "null", "-"])
    out, t = [], 0.0
    for line in r.stdout.splitlines():
        m = re.search(r"pts_time:([\d.]+)", line)
        if m:
            t = float(m.group(1))
        m = re.search(r"YAVG=([\d.]+)", line)
        if m:
            out.append((t, float(m.group(1))))
    return out


def motion_peaks(path: Path, top=3, sep=2.0):
    """Top distinct action moments (smoothed over 0.5s). Use these as joke anchors, never guessed times."""
    prof = motion_profile(path)
    if len(prof) < 4:
        return []
    sm = [(prof[i][0], sum(v for _, v in prof[max(0, i - 1):i + 2]) / len(prof[max(0, i - 1):i + 2])) for i in range(len(prof))]
    peaks = []
    for t, v in sorted(sm, key=lambda x: -x[1]):
        if all(abs(t - pt) >= sep for pt, _ in peaks):
            peaks.append((t, v))
        if len(peaks) >= top:
            break
    return [{"t": round(t, 2), "level": round(v, 2)} for t, v in peaks]


def make_task(clip_id: int, whisper_model="base") -> Path:
    c = store.conn()
    clip = c.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
    if clip["state"] not in ("RIGHTS_VERIFIED", "ANALYZED"):
        raise SystemExit(f"clip {clip_id} is {clip['state']}; must be RIGHTS_VERIFIED")
    tdir = S.TASKS_PENDING / f"{clip_id:04d}_analyze"
    (tdir / "frames").mkdir(parents=True, exist_ok=True)
    src = Path(clip["path"])
    dur = clip["duration"]
    # frames: 1 per ~dur/12 s, max 12
    fps = max(12 / max(dur, 1), 0.05)
    _run(["ffmpeg", "-y", "-i", str(src), "-vf", f"fps={fps:.4f},scale=480:-2", "-q:v", "4",
          str(tdir / "frames" / "f_%02d.jpg")])
    frames = sorted((tdir / "frames").glob("f_*.jpg"))
    # contact sheet with timestamps
    _run(["ffmpeg", "-y", "-i", str(src), "-vf",
          f"fps={fps:.4f},scale=320:-2,drawtext=fontfile='C\\:/Windows/Fonts/arial.ttf':text='%{{pts\\:hms}}':x=4:y=4:fontcolor=white:box=1:boxcolor=black@0.6,tile=4x3",
          "-frames:v", "1", str(tdir / "contact_sheet.jpg")])
    # transcript (local whisper)
    transcript = ""
    try:
        from faster_whisper import WhisperModel
        global _WM
        if _WM is None:
            _WM = WhisperModel(whisper_model, device="cpu", compute_type="int8")
        m = _WM
        segs, _ = m.transcribe(str(src), vad_filter=True)
        transcript = "\n".join(f"[{s.start:.1f}-{s.end:.1f}] {s.text.strip()}" for s in segs)
    except Exception as e:
        transcript = f"(transcription unavailable: {e})"
    (tdir / "transcript.txt").write_text(transcript or "(no speech detected)", encoding="utf-8")
    task = {
        "type": "analyze", "clip_id": clip_id, "title": clip["title"], "duration": dur,
        "video": str(src), "skill": "skills/analyze-clip.md",
        "frame_interval_sec": round(1 / fps, 2), "frames": [f.name for f in frames],
        "loudness_peaks": loudness_peaks(src),
        "motion_peaks": motion_peaks(src),
        "write_result_to": str(S.TASKS_DONE / f"{clip_id:04d}_analyze" / "result.json"),
    }
    (tdir / "task.json").write_text(json.dumps(task, indent=2), encoding="utf-8")
    (tdir / "schema.json").write_text(json.dumps(ANALYZE_SCHEMA, indent=2), encoding="utf-8")
    return tdir


def validate_analyze(result_path: Path) -> list[str]:
    errs = []
    d = json.loads(result_path.read_text(encoding="utf-8"))
    for k in ANALYZE_SCHEMA["required"]:
        if k not in d:
            errs.append(f"missing '{k}'")
    if errs:
        return errs
    if not 0 <= d["funny_score"] <= 10:
        errs.append("funny_score must be 0-10")
    b = d["best_cut"]
    if not (0 <= b["start"] < b["end"]):
        errs.append("best_cut start/end invalid")
    for w in d["preserve_audio_windows"]:
        if len(w) != 2 or w[0] >= w[1]:
            errs.append(f"bad preserve window {w}")
    if not isinstance(d["safety"].get("ok"), bool):
        errs.append("safety.ok must be bool")
    return errs
