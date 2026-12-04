"""Automated QC for rendered clips, episodes and shorts. Writes qc/qc_report.json + agent inbox entries.
Hard fails: missing/near-silent voice in any caption slot, audio gaps (music/voice dropping out), clipping,
wrong duration, caption overlap, missing attribution."""
import json
import re
import subprocess
import time
from pathlib import Path

from config import settings as S
from db import store

REPORT = S.ROOT / "qc" / "qc_report.json"
VOICE_MIN_DB = -38.0   # mean volume of a voiced caption slot must exceed this


def _ff(args):
    return subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stderr


def slot_volume(path: Path, start: float, dur: float) -> float | None:
    err = _ff(["-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"])
    m = re.search(r"mean_volume: (-?[\d.]+) dB", err)
    return float(m.group(1)) if m else None


def voice_slots(path: Path, timeline: list[dict], offset: float = 0.0) -> list[dict]:
    """timeline: [{start, duration, text}] with start relative to the file (+offset)."""
    issues, vols = [], []
    for l in timeline:
        v = slot_volume(path, offset + l["start"], max(l["duration"] - 0.1, 0.3))
        if v is None or v < VOICE_MIN_DB:
            issues.append({"check": "voice_missing", "severity": "fail",
                           "detail": f"t={offset + l['start']:.1f}s mean {v} dB: {l['text'][:40]!r}"})
        else:
            vols.append((offset + l["start"], v, l["text"]))
    if vols:  # voice must stay consistent (music drifting up buries the voice)
        med = sorted(v for _, v, _ in vols)[len(vols) // 2]
        for t, v, tx in vols:
            if v < med - 4:
                issues.append({"check": "voice_quiet", "severity": "fail",
                               "detail": f"t={t:.1f}s {v} dB vs median {med} dB (voice buried?): {tx[:40]!r}"})
    return issues


def inspect_file(path: Path, expect_dur: float | None = None, silence: bool = True, silence_sev: str = "fail") -> list[dict]:
    issues = []
    err = _ff(["-i", str(path), "-vf", "blackdetect=d=0.5:pix_th=0.10", "-af",
               "silencedetect=n=-50dB:d=0.7,ebur128=peak=true", "-f", "null", "-"])
    for m in re.finditer(r"black_start:([\d.]+) black_end:([\d.]+)", err):
        issues.append({"check": "black_frames", "severity": "warn", "detail": f"{m[1]}s-{m[2]}s"})
    if silence:
        for m in re.finditer(r"silence_start: ([\d.]+)", err):
            issues.append({"check": "audio_gap", "severity": silence_sev, "detail": f"silence from {m[1]}s (music/voice dropped out)"})
    pk = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", err)
    if pk and float(pk[-1]) > -0.5:
        issues.append({"check": "clipping", "severity": "fail", "detail": f"true peak {pk[-1]} dBFS"})
    lufs = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    if lufs and not -20 <= float(lufs[-1]) <= -12:
        issues.append({"check": "loudness", "severity": "warn", "detail": f"{lufs[-1]} LUFS (target -16)"})
    if "Audio:" not in err:
        issues.append({"check": "no_audio", "severity": "fail", "detail": "no audio stream"})
    if expect_dur:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True)
        d = float(r.stdout.strip() or 0)
        if abs(d - expect_dur) > 0.5:
            issues.append({"check": "duration", "severity": "fail", "detail": f"{d:.1f}s vs expected {expect_dur:.1f}s"})
    return issues


def caption_overlap(lines: list[dict]) -> list[dict]:
    ls = sorted(lines, key=lambda l: l["start"])
    return [{"check": "caption_overlap", "severity": "fail", "detail": f"lines {i}/{i+1}"}
            for i in range(len(ls) - 1) if ls[i]["start"] + ls[i]["duration"] > ls[i + 1]["start"]]


def qc_clip(clip_id: int) -> list[dict]:
    c = store.conn()
    clip = c.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
    rdir = S.WORK / "render" / f"{clip_id:04d}"
    out = rdir / "clip.mp4"
    issues = []
    if not out.exists():
        issues.append({"check": "missing_render", "severity": "fail", "detail": str(out)})
    else:
        cut = json.loads((S.TASKS_DONE / f"{clip_id:04d}_analyze" / "result.json").read_text(encoding="utf-8"))["best_cut"]
        issues += inspect_file(out, cut["end"] - cut["start"], silence=False)
        lines = json.loads((rdir / "voiced.json").read_text(encoding="utf-8"))["lines"]
        issues += caption_overlap(lines)
        issues += voice_slots(out, lines)
    if not clip["attribution"]:
        issues.append({"check": "attribution", "severity": "fail", "detail": "missing attribution"})
    if clip["state"] in ("RIGHTS_HOLD", "REJECTED"):
        issues.append({"check": "rights", "severity": "fail", "detail": f"state {clip['state']}"})
    _record(f"clip:{clip_id}", issues, clip_id)
    if not any(i["severity"] == "fail" for i in issues):
        store.set_state(c, clip_id, "QC_PASSED")
    return issues


def qc_final(path: Path, expect_dur: float, name: str, timeline: list[dict], expect_segments: int,
             segments_found: int, max_sec: float | None = None, silence_sev: str = "fail", min_sec: float | None = None) -> list[dict]:
    """Final episode/short check: nothing skipped, nothing padded, voice present everywhere, music never stops."""
    issues = inspect_file(path, expect_dur, silence=True, silence_sev=silence_sev)
    if segments_found != expect_segments:
        issues.append({"check": "skipped_segments", "severity": "fail",
                       "detail": f"{segments_found} segments in file list, expected {expect_segments}"})
    issues += voice_slots(path, timeline)
    from qc import ears
    issues += ears.check(path, timeline)  # Whisper-back: is every line actually audible and intelligible?
    if max_sec and expect_dur > max_sec:
        issues.append({"check": "too_long", "severity": "fail", "detail": f"{expect_dur:.1f}s > {max_sec}s"})
    if min_sec and expect_dur < min_sec and not max_sec:
        issues.append({"check": "too_short_for_long_video", "severity": "fail",
                       "detail": f"{expect_dur:.0f}s < {min_sec:.0f}s: add about {int((min_sec - expect_dur) // 12) + 1} more clips before this can ship"})
    elif expect_dur < S.EPISODE_MIN_SEC and not max_sec:
        issues.append({"check": "pacing", "severity": "warn", "detail": f"{expect_dur:.0f}s is short for a long video"})
    _record(name, issues)
    return issues


def _record(key: str, issues: list[dict], clip_id=None):
    rep = json.loads(REPORT.read_text(encoding="utf-8")) if REPORT.exists() else {}
    rep[key] = {"ts": time.time(), "passed": not any(i["severity"] == "fail" for i in issues), "issues": issues}
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(rep, indent=2), encoding="utf-8")
    for i in issues:
        store.agent_inbox("qc_" + i["check"], f"{key}: {i['detail']}", severity=i["severity"], clip_id=clip_id)
