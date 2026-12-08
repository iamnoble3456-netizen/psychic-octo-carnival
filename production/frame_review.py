"""Frame review: before ANY video goes to the human, cut it into still sheets and look at every one (skills/frame-review.md).

    python -m production.frame_review <video> [--out DIR]

Writes next to the video (or in DIR):
  review_hook.jpg    the first 3 s: 0, 0.25, 0.5, 0.75, 1, 1.5, 2, 3 s   (the hook: is something moving and readable at once?)
  review_scenes.jpg  one frame just after every cut/scene change (ffmpeg scene score), 4 per row
  review.json        times, the hook motion score and any warnings
Nothing is judged automatically except two numbers; the agent must still look at both sheets at full size.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HOOK_T = [0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0]
SCENE_THRESH = 0.08        # ffmpeg scene score that counts as a picture change (board layouts change only part of the frame)
HOOK_MOTION_MIN = 4.0      # mean abs pixel change between 0 s and 1 s (0-255): below this the opening is a still picture
STATIC_MAX_SEC = 4.0       # longer than this without a cut is reported (long-form: the camera/teacher must still move)
THUMB_W = 480


def duration(video: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


def grab(video: Path, t: float, w: int = THUMB_W) -> Image.Image:
    """One frame at t seconds, scaled to width w."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-vf", f"scale={w}:-2",
                        "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
    if not r.stdout:
        raise RuntimeError(f"no frame at {t:.2f}s in {video}")
    from io import BytesIO
    return Image.open(BytesIO(r.stdout)).convert("RGB")


def scene_times(video: Path, thresh: float = SCENE_THRESH) -> list[float]:
    """Times of cuts/scene changes (ffmpeg's scene score)."""
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(video), "-vf", f"select='gt(scene,{thresh})',showinfo", "-an", "-f", "null", "-"],
                       capture_output=True, text=True)
    out = []
    for line in r.stderr.splitlines():
        if "showinfo" in line and "pts_time:" in line:
            out.append(round(float(line.split("pts_time:")[1].split()[0]), 3))
    return out


def motion(a: Image.Image, b: Image.Image) -> float:
    return float(np.abs(np.asarray(a, dtype=np.int16) - np.asarray(b, dtype=np.int16)).mean())


def long_gaps(times: list[float], total: float, limit: float = STATIC_MAX_SEC) -> list[tuple[float, float]]:
    """Stretches longer than `limit` seconds with no cut (start, end)."""
    edges = [0.0, *times, total]
    return [(round(a, 2), round(b, 2)) for a, b in zip(edges, edges[1:]) if b - a > limit]


def sheet(frames: list[tuple[float, Image.Image]], per_row: int = 4) -> Image.Image:
    w, h = frames[0][1].size
    rows = (len(frames) + per_row - 1) // per_row
    out = Image.new("RGB", (per_row * w, rows * (h + 26)), (20, 20, 20))
    d = ImageDraw.Draw(out)
    try:
        f = ImageFont.truetype("arial.ttf", 18)
    except OSError:
        f = ImageFont.load_default()
    for i, (t, im) in enumerate(frames):
        x, y = (i % per_row) * w, (i // per_row) * (h + 26)
        out.paste(im, (x, y + 26))
        d.text((x + 6, y + 3), f"{t:6.2f} s", fill=(255, 220, 60), font=f)
    return out


def review(video: Path, out: Path | None = None) -> dict:
    video = Path(video)
    out = Path(out or video.parent)
    out.mkdir(parents=True, exist_ok=True)
    total = duration(video)
    hook = [(t, grab(video, t)) for t in HOOK_T if t < total]
    sheet(hook).save(out / "review_hook.jpg", quality=88)
    cuts = scene_times(video)
    picks = [min(total - 0.05, t + 0.15) for t in cuts] or [total / 2]
    sheet([(t, grab(video, t)) for t in picks[:64]]).save(out / "review_scenes.jpg", quality=85)
    m = motion(hook[0][1], next(im for t, im in hook if t >= 1.0)) if total > 1.0 else 0.0
    warn = []
    if m < HOOK_MOTION_MIN:
        warn.append(f"hook: almost no change between 0 s and 1 s (motion {m:.1f} < {HOOK_MOTION_MIN}): open on movement")
    gaps = long_gaps(cuts, total)
    if gaps:
        warn.append(f"{len(gaps)} stretch(es) over {STATIC_MAX_SEC:.0f} s without a cut: {gaps[:6]} (fine only if the camera/teacher moves)")
    if len(cuts) > 64:
        warn.append(f"{len(cuts)} cuts; only the first 64 are on review_scenes.jpg")
    info = {"video": str(video), "seconds": round(total, 2), "cuts": cuts, "hook_motion": round(m, 2), "warnings": warn,
            "sheets": [str(out / "review_hook.jpg"), str(out / "review_scenes.jpg")]}
    (out / "review.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return info


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("video")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    info = review(Path(a.video), Path(a.out) if a.out else None)
    print(f"{info['seconds']} s, {len(info['cuts'])} cuts, hook motion {info['hook_motion']}")
    for s in info["sheets"]:
        print("LOOK AT:", s)
    for w in info["warnings"]:
        print("WARN:", w)


if __name__ == "__main__":
    main(sys.argv[1:])
