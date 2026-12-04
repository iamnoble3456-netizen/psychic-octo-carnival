"""Objective music scoring (numpy + ffmpeg only): tempo, energy, steadiness. Higher = better UNDER narration.
Score favours: 95-135 BPM (playful), moderate steady energy (no loud swells that fight the voice), little silence."""
import json
import subprocess
from pathlib import Path

import numpy as np

from config import settings as S

SCORED = S.WORK / "audio" / "bgm_scored.json"
SR = 11025


def _pcm(path: Path, max_sec=120) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-t", str(max_sec), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True)
    return np.frombuffer(r.stdout, dtype=np.float32)


def analyze(path: Path) -> dict:
    x = _pcm(path)
    if len(x) < SR * 10:
        return {"ok": False}
    hop = 256
    n = len(x) // hop
    frames = x[: n * hop].reshape(n, hop)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    env = np.diff(np.maximum(rms, 0), prepend=rms[0])
    env = np.maximum(env, 0)
    env = (env - env.mean()) / (env.std() + 1e-9)
    ac = np.correlate(env, env, mode="full")[len(env) - 1:]
    fps = SR / hop
    lo, hi = int(fps * 60 / 180), int(fps * 60 / 60)  # 60..180 BPM
    lag = lo + int(np.argmax(ac[lo:hi]))
    bpm = 60 * fps / lag
    while bpm < 80:
        bpm *= 2
    while bpm > 160:
        bpm /= 2
    db = 20 * np.log10(rms + 1e-9)
    block = int(fps * 4)
    blocks = [db[i:i + block].mean() for i in range(0, len(db) - block, block)]
    steady = float(np.std(blocks))                    # dB swing between 4 s blocks (lower = steadier)
    silence = float((db < -50).mean())
    mean_db = float(np.mean(db))
    tempo_score = max(0.0, 1 - abs(bpm - 115) / 45)
    steady_score = max(0.0, 1 - steady / 8)
    score = 0.45 * tempo_score + 0.4 * steady_score + 0.15 * (1 - min(silence * 5, 1))
    return {"ok": True, "bpm": round(float(bpm), 1), "steadiness_db": round(steady, 2), "silence": round(silence, 3),
            "mean_db": round(mean_db, 1), "score": round(float(score), 3)}


def score_all(bgm_dir: Path | None = None) -> list[dict]:
    d = bgm_dir or (S.WORK / "audio" / "bgm")
    old = json.loads(SCORED.read_text(encoding="utf-8")) if SCORED.exists() else {}
    for p in sorted(d.glob("*.mp3")):
        if p.name in old and old[p.name].get("mtime") == p.stat().st_mtime:
            continue
        a = analyze(p)
        a["mtime"] = p.stat().st_mtime
        old[p.name] = a
    SCORED.write_text(json.dumps(old, indent=2), encoding="utf-8")
    return sorted(((k, v) for k, v in old.items() if v.get("ok")), key=lambda kv: -kv[1]["score"])


def scores() -> dict:
    return json.loads(SCORED.read_text(encoding="utf-8")) if SCORED.exists() else {}
