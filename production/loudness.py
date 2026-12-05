"""Loudness for Shorts: measure with ffmpeg's EBU R128 meter and fit the final file to a target (YouTube plays around -14 LUFS; a quieter file
is not turned up, so it just sounds weak next to the videos around it). A gentle compressor plus a peak limiter lets the average rise without clipping."""
import re
import subprocess
from pathlib import Path

TARGET = -14.0
CEILING = -2.0                      # dBFS, leaves room for AAC / inter-sample overshoot (true peak ends near -1.5)


def parse_ebur128(text: str) -> dict:
    """Last 'I: x LUFS' and true 'Peak: y dBFS' of ffmpeg's ebur128 summary."""
    i = re.findall(r"\bI:\s+(-?\d+(?:\.\d+)?)\s+LUFS", text)
    pk = re.findall(r"\bPeak:\s+(-?\d+(?:\.\d+)?)\s+dBFS", text)
    if not i:
        raise ValueError("no loudness summary in ffmpeg output")
    return {"lufs": float(i[-1]), "peak": float(pk[-1]) if pk else 0.0}


def measure(path: Path) -> dict:
    r = subprocess.run(["ffmpeg", "-nostats", "-i", str(path), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True)
    return parse_ebur128(r.stderr)


def chain(gain_db: float, ceiling_db: float = CEILING) -> str:
    """Audio filter: light glue compression, make-up gain, then a look-ahead peak limiter at the ceiling."""
    lim = 10 ** (ceiling_db / 20)
    return (f"acompressor=threshold=-20dB:ratio=2:attack=10:release=150,volume={gain_db:.2f}dB,"
            f"alimiter=limit={lim:.3f}:attack=5:release=60:level=0")


def fit(path: Path, target: float = TARGET, ceiling: float = CEILING, tol: float = 0.6, tries: int = 3) -> dict:
    """Re-encode the audio of `path` in place so its integrated loudness is within `tol` LU of `target` and its peak stays under the ceiling.
    Video is copied untouched. Returns {'lufs', 'peak', 'gain', 'tries'} of the file as left on disk."""
    src = path.with_suffix(".pre.mp4")
    path.replace(src)
    m = measure(src)
    gain, best = target - m["lufs"], None
    try:
        for n in range(1, tries + 1):
            tmp = path.with_suffix(".fit.mp4")
            r = subprocess.run(["ffmpeg", "-y", "-i", str(src), "-map", "0:v", "-map", "0:a", "-af", chain(gain, ceiling), "-c:v", "copy", "-c:a", "aac",
                                "-ar", "48000", "-b:a", "192k", "-movflags", "+faststart", str(tmp)], capture_output=True, text=True)
            if r.returncode:
                raise RuntimeError(r.stderr[-400:])
            o = measure(tmp)
            err = target - o["lufs"]
            cand = {**o, "gain": round(gain, 2), "tries": n}
            if best is None or abs(err) < abs(target - best["lufs"]):
                tmp.replace(path); best = cand
            else:
                tmp.unlink(missing_ok=True)
            if abs(err) <= tol and o["peak"] <= ceiling + 0.5:
                break
            gain += err
    finally:
        if not path.exists():
            src.replace(path)
        else:
            src.unlink(missing_ok=True)
    return best
