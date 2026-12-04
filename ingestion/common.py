import json
import re
import subprocess
from pathlib import Path

import requests

from config import settings as S

UA = {"User-Agent": "stop-scrolling-pipeline/0.1"}


def slug(s: str, n: int = 50) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-")[:n] or "clip"


def probe_duration(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "json", str(p)], capture_output=True, text=True)
    try:
        return float(json.loads(r.stdout)["format"]["duration"])
    except Exception:
        return 0.0


def download(url: str, dest: Path, headers=None) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=60, headers={**UA, **(headers or {})}) as r:
        r.raise_for_status()
        size = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                size += len(chunk)
                if size > S.MAX_DOWNLOAD_MB * (1 << 20):
                    raise RuntimeError("download too large")
                f.write(chunk)
    return dest
