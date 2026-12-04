"""Automatic sound-effect placement. The writer adds `sfx: [{"name": "boing", "t": 6.8}]` to a clip's write result
(t = seconds into the CUT, anchored to a verified event). This module validates each cue, so a bad cue is rejected
instead of silently mixed, and resolves it to a CC0/CC-BY file from config/sfx.json."""
import json
import subprocess
from functools import lru_cache
from pathlib import Path

from config import settings as S

CATALOG = S.ROOT / "config" / "sfx.json"
MAX_PER_CLIP = 3
MIN_GAP = 2.0          # seconds between cues, so effects stay punchlines and not wallpaper
VOICE_MARGIN = 0.15    # an effect may not start inside a spoken line (it would bury the words)
DEFAULT_DB = -8.0


def catalog() -> dict:
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def _file(name: str, cat: dict) -> Path | None:
    entry = cat.get(name)
    if not entry:
        return None
    p = S.ROOT / entry["file"]
    return p if p.exists() else None


@lru_cache(maxsize=None)
def norm_db(path: str) -> float:
    """dB to add so the file's mean level sits at -20 dB (measured; loudnorm is avoided because it breaks adelay on short files)."""
    e = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
    try:
        return round(-20.0 - float(e.split("mean_volume:")[1].split("dB")[0]), 1)
    except (IndexError, ValueError):
        return 0.0


def resolve(cues: list, cut_len: float, lines: list, cat: dict | None = None) -> tuple[list, list[str]]:
    """Return (usable cues with file+gain, problems). Problems are reported to the agent inbox by the caller."""
    cat = cat if cat is not None else catalog()
    good, problems = [], []
    last = -99.0
    for c in sorted(cues or [], key=lambda x: x.get("t", 0)):
        n, t = c.get("name", ""), c.get("t")
        if t is None or not isinstance(t, (int, float)):
            problems.append(f"sfx {n!r}: missing time t")
            continue
        f = _file(n, cat)
        if f is None:
            problems.append(f"sfx {n!r}: unknown or missing file (known: {', '.join(sorted(cat))})")
            continue
        if not 0.2 <= t <= cut_len - 0.3:
            problems.append(f"sfx {n!r} at {t}s is outside the cut (0.2..{cut_len - 0.3:.1f}s)")
            continue
        if any(l["start"] - VOICE_MARGIN < t < l["start"] + l.get("duration", 0) for l in lines):
            problems.append(f"sfx {n!r} at {t}s lands inside a spoken line: move it to a gap")
            continue
        if t - last < MIN_GAP:
            problems.append(f"sfx {n!r} at {t}s is within {MIN_GAP}s of the previous effect")
            continue
        if len(good) >= MAX_PER_CLIP:
            problems.append(f"sfx {n!r}: more than {MAX_PER_CLIP} per clip")
            continue
        good.append({"name": n, "t": round(float(t), 2), "file": str(f), "norm_db": norm_db(str(f)), "gain_db": float(c.get("gain_db", cat[n].get("gain_db", DEFAULT_DB)))})
        last = t
    return good, problems
