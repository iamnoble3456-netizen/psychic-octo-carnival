"""4K for every video this app makes (the human, 2026-12-19: "any video this app produce is 4k quality only ... all niches").

Every builder renders and checks its video at 1080p (captions, QC, frame review and lip-sync are tuned there), then writes ONE upload
copy at 4K with `upload_copy`: the finished video upscaled once (Lanczos + light sharpening), HEVC (nvenc p7, cq 18), audio copied as
is (its loudness was measured on the final encode). Orientation is kept: 1080x1920 -> 2160x3840, 1920x1080 -> 3840x2160.
YouTube serves 4K uploads with its higher-bitrate codec, which keeps the line art, captions and footage crisp on every screen.
The 4K copy is the file to upload; publish/youtube.py refuses a folder without it (`for_upload`)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

FPS_GOP = 60
ENC = ["-c:v", "hevc_nvenc", "-preset", "p7", "-tune", "hq", "-rc", "vbr", "-cq", "18", "-b:v", "0", "-profile:v", "main",
       "-pix_fmt", "yuv420p", "-tag:v", "hvc1", "-g", str(FPS_GOP)]
SHARPEN = "unsharp=5:5:0.35:5:5:0.0"


def size_of(path: Path) -> tuple[int, int]:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "json",
                        str(path)], capture_output=True, text=True)
    s = json.loads(r.stdout or "{}").get("streams", [{}])[0]
    return int(s.get("width", 0)), int(s.get("height", 0))


def target(w: int, h: int) -> tuple[int, int]:
    """The 4K frame for a video of this shape: 2160 px on the short side, the long side scaled to match (even)."""
    if not (w and h):
        raise ValueError("no video stream")
    k = 2160 / min(w, h)
    return (round(w * k / 2) * 2, round(h * k / 2) * 2)


def name_for(src: Path) -> Path:
    """`short.mp4` -> `short_4k.mp4`, `episode.mp4` -> `episode_4k.mp4`, `<title>.mp4` -> `<title> 4K.mp4`."""
    src = Path(src)
    if src.stem in ("short", "episode", "video"):
        return src.with_name(f"{src.stem}_4k.mp4")
    return src.with_name(f"{src.stem} 4K.mp4")


def upload_copy(src: Path, dst: Path | None = None) -> Path:
    src = Path(src)
    dst = Path(dst) if dst else name_for(src)
    tw, th = target(*size_of(src))
    r = subprocess.run(["ffmpeg", "-y", "-i", str(src), "-vf", f"scale={tw}:{th}:flags=lanczos,{SHARPEN}", *ENC,
                        "-c:a", "copy", "-movflags", "+faststart", str(dst)], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.returncode or not dst.exists():
        raise SystemExit("4k failed:\n" + r.stderr[-800:])
    w, h = size_of(dst)
    if min(w, h) < 2160:
        raise SystemExit(f"4k failed: {dst.name} is {w}x{h}")
    return dst


def for_upload(src: Path) -> Path | None:
    """The 4K file that goes with this video, or None when it is missing or not 4K."""
    p = name_for(Path(src))
    return p if p.exists() and min(size_of(p)) >= 2160 else None
