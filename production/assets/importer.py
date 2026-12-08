"""Bake a provider's raw output (a green-screen mp4 or png) into the permanent character library. Offline and repeatable.

raw green file -> key green (identity.key_green) -> edge polish (teacher2.polish) -> scale to the character's height -> feet on one baseline
  action: assets/actions/<char>/<id>/frames.webp (lossless animated RGBA) + meta.json (fps, frames, foot point, loop, source)
  still:  assets/rig/<char>/<id>.png + <id>.json (source, frame picked)  -- a still can be cut from any clip at the item's `at`
The raw file is kept too (assets/raw/<char>/<id>.*), so the library can always be rebuilt without the provider that made it.
"""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from config import settings as S
from production import identity, teacher2
from production.assets import catalog

RAW = S.ROOT / "assets" / "raw"
VIDEO = (".mp4", ".webm", ".mov")
PAD = 24                       # px of clear margin kept around the union of all frames
EDGE_BLUR = 0.6              # edge rounding per unit of enlargement: small sheet art enlarged ~4x shows ~4 px stair steps
SHARP_WINDOW = 0.06            # a still is the sharpest frame within +-6% of the clip around its `at`


def rel(p: Path) -> str:
    """Repo-relative path for meta files (absolute when outside the repo, e.g. in tests)."""
    try:
        return Path(p).resolve().relative_to(S.ROOT).as_posix()
    except ValueError:
        return str(p)


# ---------------------------------------------------------------- reading

def read_frames(src: Path, fps: float | None = None) -> tuple[list[Image.Image], float]:
    """RGB frames of a clip (or the one image) and the clip's frame rate."""
    src = Path(src)
    if src.suffix.lower() not in VIDEO:
        return [Image.open(src).convert("RGB")], 0.0
    rate = fps or probe_fps(src)
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), *(["-r", f"{fps}"] if fps else []),
                        str(Path(td) / "%05d.png")], check=True)
        frames = [Image.open(f).convert("RGB") for f in sorted(Path(td).glob("*.png"))]
    return frames, rate


def probe_fps(src: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate",
                        "-of", "csv=p=0", str(src)], capture_output=True, text=True, check=True).stdout.strip()
    n, _, d = r.partition("/")
    return float(n) / float(d or 1) if float(d or 1) else 0.0


# ---------------------------------------------------------------- geometry

def bbox(rgba: np.ndarray, thr: int = 100) -> tuple[int, int, int, int] | None:
    ys, xs = np.where(rgba[..., 3] > thr)
    if not len(ys):
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def foot(rgba: np.ndarray, band: int = 12) -> tuple[int, int]:
    """Middle of the lowest opaque rows (between the feet) and the floor line."""
    ys, xs = np.where(rgba[..., 3] > 100)
    y = int(ys.max())
    low = xs[ys >= y - band]
    return int((low.min() + low.max()) / 2), y


def ref_height(char: str) -> int:
    """Standing height in px the character is stored at: its own idle if baked, else the prof's sheet idle x height_ratio."""
    cat = catalog.load()
    own = catalog.path(char, "idle", cat)
    if own is not None:
        b = bbox(np.array(Image.open(own).convert("RGBA")))
        return b[3] - b[1]
    prof = catalog.path("prof", "idle", cat)
    base = 840 if prof is None else (lambda b: b[3] - b[1])(bbox(np.array(Image.open(prof).convert("RGBA"))))
    return round(base * cat["characters"][char].get("height_ratio", 1.0))


def sharpness(rgba: np.ndarray) -> float:
    """Variance of the Laplacian over the figure (motion blur and soft frames score low)."""
    g = rgba[..., :3].astype("float32") @ np.array([0.299, 0.587, 0.114], "float32")
    lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    m = rgba[1:-1, 1:-1, 3] > 200
    return float(lap[m].var()) if m.sum() > 50 else 0.0


def pick_frame(frames: list[np.ndarray], at: float, window: float = SHARP_WINDOW) -> int:
    n = len(frames)
    if n == 1:
        return 0
    c = round(max(0.0, min(1.0, at)) * (n - 1))
    w = max(1, round(window * n))
    lo, hi = max(0, c - w), min(n - 1, c + w)
    return max(range(lo, hi + 1), key=lambda i: sharpness(frames[i]))


# ---------------------------------------------------------------- cleaning

def keep_figure(t: np.ndarray, step: int = 4, min_share: float = 0.02) -> np.ndarray:
    """Zero stray keyed specks: label blobs on a 1/step grid (fast enough for whole clips; identity.clean_tile walks every pixel)
    and keep those with at least min_share of the biggest blob's area, plus a small margin so the kept edge is not clipped."""
    small = np.asarray(Image.fromarray(t[..., 3]).resize((max(1, t.shape[1] // step), max(1, t.shape[0] // step)), Image.BOX)) > 20
    if not small.any():
        return t
    # areas per blob: flood again, cheap on the small grid
    from collections import deque
    lab = np.zeros(small.shape, "int32")
    areas, n = [0], 0
    H, W = small.shape
    for y0, x0 in zip(*np.where(small)):
        if lab[y0, x0]:
            continue
        n += 1
        q, a = deque([(y0, x0)]), 0
        lab[y0, x0] = n
        while q:
            y, x = q.popleft(); a += 1
            for yy in (y - 1, y, y + 1):
                for xx in (x - 1, x, x + 1):
                    if 0 <= yy < H and 0 <= xx < W and small[yy, xx] and not lab[yy, xx]:
                        lab[yy, xx] = n; q.append((yy, xx))
        areas.append(a)
    areas = np.array(areas)
    ok = areas >= max(1, min_share * areas.max())
    ok[0] = False
    m = Image.fromarray((ok[lab] * 255).astype("uint8")).filter(ImageFilter.MaxFilter(3)).resize((t.shape[1], t.shape[0]), Image.NEAREST)
    t = t.copy()
    t[..., 3] = np.where(np.asarray(m) > 0, t[..., 3], 0)
    return t


def despill_edge(t: np.ndarray, reach: int = 8) -> np.ndarray:
    """Green that soaked into the line art where the drawing touches the screen turns yellow-green after keying (e.g. the tip of
    Marie's glasses). Within `reach` px of the cut edge only, recolour such pixels to the outline ink. Yellows inside the figure
    (a gold brooch) are far from the edge and stay."""
    a = t[..., 3]
    near = np.asarray(Image.fromarray(((a < 128) * 255).astype("uint8")).filter(ImageFilter.MaxFilter(2 * reach + 1))) > 0
    rgb = t[..., :3].astype("int32")
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    spill = near & (a > 0) & (g >= r - 25) & (g > b + 35) & (g > 90)
    if not spill.any():
        return t
    t = t.copy()
    ink = np.array(teacher2.OUTLINE, "int32")
    w = np.clip((g - b - 35) / 60.0, 0.4, 1.0)[spill][:, None]
    t[..., :3][spill] = (rgb[spill] * (1 - w) + ink * w).astype("uint8")
    return t


def ink_clear(t: np.ndarray) -> np.ndarray:
    """Give fully clear pixels the outline colour before polishing. polish() fills tiny enclosed gaps (keying noise) opaque, keeping
    their colour: a real sliver of green screen enclosed by the drawing (between Marie's glasses arm and cheek) came out olive.
    As ink it reads as part of the line. Clear pixels stay clear everywhere else."""
    t = t.copy()
    t[..., :3][t[..., 3] < 20] = teacher2.OUTLINE
    return t


def clean(frame: Image.Image) -> np.ndarray:
    """Key the green, keep the figure (drop keyed specks), polish the edge."""
    t = ink_clear(despill_edge(keep_figure(np.array(identity.key_green(frame)))))
    return despill_edge(np.array(teacher2.polish(Image.fromarray(t, "RGBA"))))


def scale_to(frames: list[np.ndarray], height: int, ref_frames: int = 6) -> list[np.ndarray]:
    """One scale for the whole clip, from the standing height of its first frames (a bow or crouch later must not shrink it).
    Clips smaller than the target are enlarged with the project's Real-ESRGAN first, so nothing is blown up blurry."""
    hs = [b[3] - b[1] for b in (bbox(f) for f in frames[:ref_frames]) if b]
    if not hs:
        raise ValueError("no figure found in the clip (is the background green?)")
    k = height / float(np.median(hs))
    if k > 1.15:
        frames = [identity.upscale(f) for f in frames]
        k /= identity.SCALE
    if abs(k - 1) < 0.005:
        return frames
    return [identity._premul_resize(f, (max(1, round(f.shape[1] * k)), max(1, round(f.shape[0] * k)))) for f in frames]


def on_canvas(frames: list[np.ndarray]) -> tuple[list[np.ndarray], tuple[int, int]]:
    """Crop every frame to the union box (+PAD) so they share one canvas; returns the frames and frame 0's foot point."""
    boxes = [b for b in (bbox(f) for f in frames) if b]
    x0 = max(0, min(b[0] for b in boxes) - PAD)
    y0 = max(0, min(b[1] for b in boxes) - PAD)
    x1 = max(b[2] for b in boxes) + PAD
    y1 = max(b[3] for b in boxes) + 2
    out = []
    for f in frames:
        c = np.zeros((y1 - y0, x1 - x0, 4), "uint8")
        part = f[y0:y1, x0:x1]
        c[:part.shape[0], :part.shape[1]] = part
        out.append(c)
    return out, foot(out[0])


# ---------------------------------------------------------------- import

def keep_raw(char: str, item_id: str, src: Path, source: dict) -> Path:
    d = RAW / char
    d.mkdir(parents=True, exist_ok=True)
    dst = d / f"{item_id}{Path(src).suffix.lower()}"
    if Path(src).resolve() != dst.resolve():
        shutil.copyfile(src, dst)
    (d / f"{item_id}.json").write_text(json.dumps(source, indent=1), encoding="utf-8")
    return dst


def import_action(char: str, item_id: str, src: Path, source: dict, fps: float | None = None) -> Path:
    it = catalog.items(char)[item_id]
    if it["kind"] != "action":
        raise ValueError(f"{item_id} is a {it['kind']}, not an action")
    raw = keep_raw(char, item_id, src, source)
    rgb, rate = read_frames(raw, fps)
    frames, ft = on_canvas(scale_to([clean(f) for f in rgb], ref_height(char)))
    d = catalog.ACTIONS / char / item_id
    d.mkdir(parents=True, exist_ok=True)
    ims = [Image.fromarray(f, "RGBA") for f in frames]
    ms = round(1000 / (rate or 24))
    ims[0].save(d / "frames.webp", save_all=True, append_images=ims[1:], lossless=True, duration=ms, loop=0)
    meta = {"char": char, "id": item_id, "fps": rate or 24, "frames": len(ims), "size": list(ims[0].size), "foot": list(ft),
            "loop": bool(it.get("loop")), "source": source, "raw": rel(raw), "approved": False}
    (d / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return d


def import_still(char: str, item_id: str, src: Path, source: dict, at: float | None = None) -> Path:
    it = catalog.items(char)[item_id]
    if it["kind"] == "action":
        raise ValueError(f"{item_id} is an action")
    raw = keep_raw(char, item_id, src, source)
    rgb, _ = read_frames(raw)
    at = (it.get("make") or {}).get("at", 0.5) if at is None else at
    cleaned = [clean(f) for f in rgb]
    if len(cleaned) > 1:                  # a clip starts standing: scale from its first frames, then cut the pose
        cleaned = scale_to(cleaned, ref_height(char))
    elif not it.get("standing", True):    # one picture of a bent / seated pose cannot be measured against the standing height
        raise ValueError(f"{item_id} is not a standing pose: import it from a clip that starts standing")
    i = pick_frame(cleaned, at)
    return save_still(char, item_id, cleaned[i], {**source, "frame": i, "of": len(rgb)}, raw, scaled=len(cleaned) > 1)


def still_from_action(char: str, item_id: str) -> Path:
    """A still whose catalog entry says make.from=action + make.action: cut it from that baked action clip."""
    it = catalog.items(char)[item_id]
    act = (it.get("make") or {}).get("action")
    d = catalog.path(char, act) if act else None
    if d is None:
        raise FileNotFoundError(f"{char}/{item_id}: action {act!r} is not baked yet")
    clip = Image.open(d / "frames.webp")
    frames = []
    for k in range(clip.n_frames):
        clip.seek(k)
        frames.append(np.array(clip.convert("RGBA")))
    i = pick_frame(frames, it["make"].get("at", 0.5))
    return save_still(char, item_id, frames[i], {"provider": "action", "action": act, "frame": i}, None, scaled=True)


def save_still(char: str, item_id: str, rgba: np.ndarray, source: dict, raw: Path | None, scaled: bool = False) -> Path:
    if not scaled and it_kind(char, item_id) == "still":
        rgba = scale_to([rgba], ref_height(char), ref_frames=1)[0]
    b = bbox(rgba)
    rgba = rgba[max(0, b[1] - PAD):b[3] + 2, max(0, b[0] - PAD):b[2] + PAD]
    d = catalog.RIG / char
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{item_id}.png"
    Image.fromarray(rgba, "RGBA").save(f)
    meta = {"char": char, "id": item_id, "size": [rgba.shape[1], rgba.shape[0]], "foot": list(foot(rgba)),
            "source": source, "raw": rel(raw) if raw else None, "approved": False}
    f.with_suffix(".json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return f


def import_sheet(char: str, spec: dict, log=print) -> list[Path]:
    """A character sheet on green (catalog characters.<char>.sheets): slice the figures in reading order, enlarge with Real-ESRGAN,
    polish, and scale the whole sheet by ONE factor taken from its idle figure, so the poses keep their true sizes."""
    sheet = Image.open(S.ROOT / spec["file"]).convert("RGB")
    small = teacher2.figures(sheet)                                  # measure first: how much must this sheet grow?
    order = spec["order"]
    if len(small) != len(order):
        raise RuntimeError(f"{spec['file']}: found {len(small)} figures, expected {len(order)}")
    ref = small[order.index("idle")] if "idle" in order else small[0]
    k = ref_height(char) / (bbox(ref)[3] - bbox(ref)[1])
    if k > 1.15:
        # enlarge the WHOLE sheet (still on its green) before keying: the upscaler draws smooth outlines against green, and the cut
        # is then made at full size. Keying first and enlarging the cut-outs magnifies the 1-px stair steps of the key.
        rgb = np.dstack([np.asarray(sheet), np.full(sheet.size[::-1], 255, "uint8")])
        sheet = Image.fromarray(identity.upscale(rgb)[..., :3], "RGB")
        k /= identity.SCALE
    figs = teacher2.figures(sheet)
    if len(figs) != len(order):
        raise RuntimeError(f"{spec['file']} (enlarged): found {len(figs)} figures, expected {len(order)}")
    out = []
    for iid, t in zip(order, figs):
        if not iid:
            continue
        big = despill_edge(keep_figure(t))
        big = identity._premul_resize(big, (max(1, round(big.shape[1] * k)), max(1, round(big.shape[0] * k))))
        big = despill_edge(np.array(teacher2.polish(Image.fromarray(ink_clear(big), "RGBA"), blur=max(1.1, EDGE_BLUR * k * identity.SCALE / 2))))
        out.append(save_still(char, iid, big, {"provider": "sheet", "file": spec["file"], "figure": order.index(iid)},
                              None, scaled=True))
        log(f"  {char}/{iid}: {big.shape[1]}x{big.shape[0]}")
    return out


def it_kind(char: str, item_id: str) -> str:
    return catalog.items(char)[item_id]["kind"]


def import_any(char: str, item_id: str, src: Path, source: dict) -> Path:
    """Route a raw file to the right importer by the catalog kind (mouth pictures are cut by the rig builder, not here)."""
    kind = it_kind(char, item_id)
    if kind == "action":
        return import_action(char, item_id, src, source)
    if kind == "still":
        return import_still(char, item_id, src, source)
    raise ValueError(f"{item_id}: mouths come from the character's mouth chart (production/teacher2 rig build)")


def load_action(d: Path) -> tuple[list[Image.Image], dict]:
    """Runtime reader: the baked RGBA frames and their meta."""
    meta = json.loads((Path(d) / "meta.json").read_text(encoding="utf-8"))
    clip = Image.open(Path(d) / "frames.webp")
    out = []
    for k in range(clip.n_frames):
        clip.seek(k)
        out.append(clip.convert("RGBA").copy())
    return out, meta


def approve(char: str, item_id: str, ok: bool = True) -> Path:
    p = catalog.path(char, item_id)
    if p is None:
        raise FileNotFoundError(f"{char}/{item_id} is not baked")
    m = (p / "meta.json") if p.is_dir() else p.with_suffix(".json")
    meta = json.loads(m.read_text(encoding="utf-8")) if m.exists() else {}
    meta["approved"] = ok
    m.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return m
