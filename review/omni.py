"""Client for the omni watcher (video + audio). Cuts the source to the analysed best_cut, runs the 3.12 worker as a subprocess,
and cross-checks the model's sound events against measured loudness peaks (prep.tasks.loudness_peaks).
Sounds can be PART OF THE JOKE: results feed skills/analyze-clip.md (preserve_audio_windows) and skills/write-comedy.md."""
import json
import re
import subprocess
from pathlib import Path

from config import settings as S
from db import store

PY = S.ROOT / ".venv-omni" / "Scripts" / "python.exe"
WORKER = S.ROOT / "review" / "omni_worker.py"
MODEL_DIR = S.WORK / "models" / "MiniCPM-o-4_5"
OUT = S.WORK / "watch"

SOUNDS_PROMPT = (
    "Watch the video and LISTEN to its audio track. List the distinct sounds you actually hear (animal vocalizations, impacts, "
    "splashes, squeaks, music, human speech) with the time in seconds from the start of this clip when each begins, and rate each "
    "0-10 for how funny that sound is on its own (a sound that could be the punchline of a joke). Do not invent sounds that are not "
    'there; if the clip is silent or only ambient noise say so. Reply ONLY JSON: {"sounds":[{"t":<seconds>,"what":"<=10 words","comedy":<0-10>}],'
    '"has_speech":true|false,"mood":"<=6 words"}')


def has_audio(path: str, start: float = 0.0, end: float | None = None) -> bool:
    """REAL sound present? (many stock files carry a digital-silence audio track: -91 dB). Measured, not assumed."""
    args = ["ffmpeg", "-v", "info", "-ss", f"{start:.2f}"] + (["-to", f"{end:.2f}"] if end else []) + ["-i", path, "-vn", "-af", "volumedetect", "-f", "null", "-"]
    e = subprocess.run(args, capture_output=True, text=True).stderr
    m = re.search(r"max_volume: (-?[\d.]+) dB", e)
    return bool(m) and float(m.group(1)) > -50.0


def rms_series(src: str, start: float, end: float, hop: float = 0.25) -> list[tuple[float, float]]:
    """[(t_rel_to_cut, rms_db)] measured by ffmpeg inside the cut (deterministic ground truth for 'is there a sound here?')."""
    n = int(16000 * hop)
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.2f}", "-to", f"{end:.2f}", "-i", src, "-vn", "-af",
                        f"aresample=16000,asetnsamples=n={n}:p=0,astats=metadata=1:reset=1,"
                        "ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-", "-f", "null", "-"], capture_output=True, text=True)
    out, t = [], 0.0
    for line in r.stdout.splitlines():
        m = re.search(r"pts_time:([\d.]+)", line)
        if m:
            t = float(m.group(1))
        m = re.search(r"RMS_level=(-?[\d.]+|-inf)", line)
        if m:
            out.append((t, -120.0 if m.group(1) == "-inf" else float(m.group(1))))
    return out


def sound_confirmed(series: list[tuple[float, float]], t: float, margin_db: float = 6.0) -> bool:
    if not series:
        return False
    vals = sorted(v for _, v in series)
    base = vals[len(vals) // 2]                              # typical level of the clip
    near = [v for tt, v in series if t - 0.4 <= tt <= t + 1.0]
    return bool(near) and max(near) >= base + margin_db


def _cut(src: str, start: float, end: float, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.2f}", "-to", f"{end:.2f}", "-i", src, "-vf", "scale=-2:480",
                        "-c:v", "libx264", "-crf", "23", "-c:a", "aac", "-ar", "16000", "-ac", "1", str(out)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("cut failed: " + r.stderr[-300:])
    return out


def _json(txt: str) -> dict:
    m = re.search(r"\{.*\}", txt, re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except Exception:
        return {}


def run_jobs(jobs: list[dict]) -> dict:
    if not (MODEL_DIR / "config.json").exists():
        raise SystemExit("omni model not downloaded (work/models/MiniCPM-o-4_5)")
    OUT.mkdir(parents=True, exist_ok=True)
    jf, of = OUT / "_omni_job.json", OUT / "_omni_out.json"
    jf.write_text(json.dumps({"model_dir": str(MODEL_DIR), "jobs": jobs}), encoding="utf-8")
    of.unlink(missing_ok=True)
    r = subprocess.run([str(PY), str(WORKER), str(jf), str(of)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode or not of.exists():
        raise SystemExit("omni worker failed:\n" + (r.stderr or r.stdout)[-1200:])
    return json.loads(of.read_text(encoding="utf-8"))


def listen(clip_ids: list[int]) -> list[dict]:
    """Sound events per clip (model) cross-checked against measured loudness peaks (code). Saved to work/watch/omni_<id>.json."""
    from prep import tasks
    c = store.conn()
    jobs, meta, silent = [], {}, []
    for cid in clip_ids:
        row = c.execute("SELECT path FROM clips WHERE id=?", (cid,)).fetchone()
        a = json.loads((S.TASKS_DONE / f"{cid:04d}_analyze" / "result.json").read_text(encoding="utf-8"))
        cut = a["best_cut"]
        if not has_audio(row["path"], cut["start"], cut["end"]):  # silent / digital-silence track: the model WOULD hallucinate sounds
            rep = {"clip_id": cid, "silent": True, "sounds": [], "note": "no real audio in the cut (measured max < -50 dB); sound design would have to be ADDED"}
            (OUT / f"omni_{cid:04d}.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
            silent.append(rep)
            continue
        vid = _cut(row["path"], cut["start"], cut["end"], OUT / "_cuts" / f"{cid:04d}.mp4")
        jobs.append({"id": cid, "video": str(vid), "prompt": SOUNDS_PROMPT})
        meta[cid] = (row["path"], cut)
    if not jobs:
        return silent
    res = run_jobs(jobs)
    out = list(silent)
    for r in res["results"]:
        cid = r["id"]
        src, cut = meta[cid]
        rep = {"clip_id": cid, "error": r.get("error"), "raw": r.get("text"), "seconds": r.get("s")}
        if not r.get("error"):
            data = _json(r["text"])
            series = rms_series(src, cut["start"], cut["end"])
            for sd in data.get("sounds", []):
                sd["verified_by_loudness"] = sound_confirmed(series, float(sd.get("t", -99)))
            data["unverified_dropped"] = [sd for sd in data.get("sounds", []) if not sd["verified_by_loudness"]]
            data["sounds"] = [sd for sd in data.get("sounds", []) if sd["verified_by_loudness"]]  # model may hallucinate: keep only measured
            top = sorted(series, key=lambda x: -x[1])[:5]
            rep["loud_moments"] = sorted(round(t_, 2) for t_, _ in top)
            rep["median_db"] = round(sorted(v for _, v in series)[len(series) // 2], 1) if series else None
            rep.update(data)
        (OUT / f"omni_{cid:04d}.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
        out.append(rep)
    return out
