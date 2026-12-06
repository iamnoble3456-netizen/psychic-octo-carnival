"""Static-picture check (the human, 2026-12-06: "things have to be constantly changing every almost 2-3 s").
Samples the video at 4 fps in small grey frames; a "still run" grows while every frame stays close to the frame that started the run
(mean absolute difference below THRESH on a 0-255 scale). Breathing and tiny bobs stay under it; a new card, a gesture, a walk, a camera
push, a chalk ring or a new caption piece go over it. The longest run is reported; over MAX_STILL seconds is a fail."""
import subprocess

import numpy as np

FPS = 4
SIZE = (192, 108)
THRESH = 2.2
MAX_STILL = 3.0


def frames(path, fps: int = FPS, size=SIZE) -> np.ndarray:
    w, h = size
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"fps={fps},scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, dtype="uint8").reshape(-1, h, w)


def still_runs(fr: np.ndarray, fps: int = FPS, thresh: float = THRESH) -> list[tuple[float, float]]:
    """(start s, length s) of every still run, longest first."""
    runs, a = [], 0
    for i in range(1, len(fr)):
        if np.abs(fr[i].astype("int16") - fr[a].astype("int16")).mean() > thresh:
            runs.append((a / fps, (i - a) / fps))
            a = i
    runs.append((a / fps, (len(fr) - a) / fps))
    return sorted(runs, key=lambda r: -r[1])


def check(path, max_still: float = MAX_STILL) -> dict:
    runs = still_runs(frames(path))
    worst = runs[0] if runs else (0.0, 0.0)
    over = [r for r in runs if r[1] > max_still]
    return {"check": "static_run", "severity": "fail" if over else "ok",
            "detail": f"longest still picture {worst[1]:.2f} s at {worst[0]:.1f} s; {len(over)} stretch(es) over {max_still:.0f} s"
                      + (": " + ", ".join(f"{s:.0f}s ({d:.1f})" for s, d in over[:6]) if over else ""),
            "runs": [[round(s, 2), round(d, 2)] for s, d in over[:20]]}
