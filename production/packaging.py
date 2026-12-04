"""Packaging: thumbnail + thumbnail prompt + metadata (title, tags, pinned comment) for every episode/short.

Deterministic defaults are generated here; an AI agent can override any field by writing
`packaging_override.json` next to the video (keys: title, thumb_clip, thumb_text, tags, pinned_comment, hook, thumb_prompt_extra)
and re-running `cli.py package <folder>`. See skills/package-video.md.
Thumbnails only use frames of the licensed clips already in the video, so rights are unchanged."""
import json
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from config import settings as S
from db import store
from production import bumpers

FONTS = ["C:/Windows/Fonts/impact.ttf", "C:/Windows/Fonts/arialbd.ttf"]
SIZES = {"wide": (1280, 720), "short": (1080, 1920)}


def channel() -> dict:
    """Channel identity (config/channel.json): name, badge, pitch, title suffixes, colors."""
    return json.loads((S.ROOT / "config" / "channel.json").read_text(encoding="utf-8"))


def _brand_badge(img: Image.Image, layout: str):
    """Top-left brand block: red STOP SCROLLING plate + yellow 'ANIMALS ROAST YOU' strip, so the thumbnail says what the channel is."""
    ch = channel()
    W, H = img.size
    d = ImageDraw.Draw(img)
    big = int(H * (0.085 if layout == "wide" else 0.05))
    small = int(big * 0.62)
    fb, fs = _font(big), _font(small)
    pad = int(big * 0.3)
    x0, y0 = int(W * 0.03), int(H * (0.04 if layout == "wide" else 0.075))  # Shorts: below the top UI bar
    tw = d.textlength(ch["name"], font=fb)
    d.rectangle((x0, y0, x0 + tw + 2 * pad, y0 + big + pad), fill=tuple(ch["brand_color"]), outline=(255, 255, 255), width=3)
    d.text((x0 + pad, y0 + pad * 0.35), ch["name"], font=fb, fill=(255, 255, 255))
    sw = d.textlength(ch["badge"], font=fs)
    y1 = y0 + big + pad
    d.rectangle((x0, y1, x0 + max(sw + 2 * pad, tw + 2 * pad), y1 + small + pad * 0.8), fill=tuple(ch["accent_color"]))
    d.text((x0 + pad, y1 + pad * 0.2), ch["badge"], font=fs, fill=(0, 0, 0))


def _font(size):
    for f in FONTS:
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def _analysis(cid):
    p = S.TASKS_DONE / f"{cid:04d}_analyze" / "result.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    for n in bumpers.KINDS:   # bumper-only clips are never analysed: use a frame from the middle of their window
        for v in bumpers.pool(n):
            if v["clip_id"] == cid:
                return {"best_cut": {"start": v["start"] + 1, "end": v["start"] + v["dur"]}, "events": [], "category": "bumper",
                        "summary": "A funny animal from the opening.", "funny_score": 0}
    raise FileNotFoundError(p)


def _best_frame_time(a):
    """Time (source seconds) of the highest-confidence verified event, else middle of the cut."""
    evs = a.get("events") or []
    cut = a["best_cut"]
    if evs:
        e = max(evs, key=lambda x: x.get("confidence", 0))
        if cut["start"] <= e["t"] <= cut["end"]:
            return e["t"]
    return (cut["start"] + cut["end"]) / 2


def _grab(cid, out: Path):
    c = store.conn()
    row = c.execute("SELECT path FROM clips WHERE id=?", (cid,)).fetchone()
    t = _best_frame_time(_analysis(cid))
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", row["path"], "-frames:v", "1", "-q:v", "2", str(out)],
                       capture_output=True, text=True)
    if r.returncode or not out.exists():
        raise SystemExit("thumbnail frame grab failed: " + r.stderr[-300:])


def _cover(img: Image.Image, size):
    """Fill the canvas: blurred full-bleed background + the frame fitted (or cover-cropped when aspect is close)."""
    W, H = size
    ar, tr = img.width / img.height, W / H
    if abs(ar - tr) < 0.25:  # close enough -> plain cover crop
        s = max(W / img.width, H / img.height)
        im = img.resize((int(img.width * s) + 1, int(img.height * s) + 1))
        l, t = (im.width - W) // 2, (im.height - H) // 2
        return im.crop((l, t, l + W, t + H))
    s = max(W / img.width, H / img.height)
    bg = img.resize((int(img.width * s) + 1, int(img.height * s) + 1))
    l, t = (bg.width - W) // 2, (bg.height - H) // 2
    bg = bg.crop((l, t, l + W, t + H)).filter(ImageFilter.GaussianBlur(28))
    s = min(W / img.width, H / img.height)
    fg = img.resize((int(img.width * s), int(img.height * s)))
    bg.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
    return bg


def _wrap(draw, text, font, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur); cur = w
    lines.append(cur)
    return lines


def make_thumbnail(cid: int, text: str, layout: str, out: Path):
    W, H = SIZES[layout]
    tmp = out.with_suffix(".frame.jpg")
    _grab(cid, tmp)
    img = _cover(Image.open(tmp).convert("RGB"), (W, H))
    tmp.unlink(missing_ok=True)
    # bottom gradient for legibility
    grad = Image.new("L", (1, H))
    for y in range(H):
        grad.putpixel((0, y), int(max(0, (y - H * 0.45) / (H * 0.55)) * 200))
    shade = Image.new("RGB", (W, H), (0, 0, 0))
    img = Image.composite(shade, img, grad.resize((W, H)))
    _brand_badge(img, layout)
    d = ImageDraw.Draw(img)
    text = text.upper()
    size = int(H * (0.17 if layout == "wide" else 0.085))
    while size > 30:
        f = _font(size)
        lines = _wrap(d, text, f, W * 0.9)
        if len(lines) <= 3 and all(d.textlength(l, font=f) <= W * 0.92 for l in lines):
            break
        size -= 4
    lh = int(size * 1.08)
    y = H - lh * len(lines) - int(H * (0.06 if layout == "wide" else 0.12))
    for i, line in enumerate(lines):
        x = (W - d.textlength(line, font=f)) / 2
        col = (255, 221, 0) if i == 0 else (255, 255, 255)
        d.text((x, y + i * lh), line, font=f, fill=col, stroke_width=max(4, size // 14), stroke_fill=(0, 0, 0))
    img.save(out, quality=92)
    return out


def _short_text(line: str, max_words=6) -> str:
    first = re.split(r"(?<=[.!?])\s", line.strip())[0].rstrip(".!?")
    return " ".join(first.split()[:max_words])


def _tags(cats):
    animals = sorted({c.split("-", 1)[1] for c in cats if c.startswith("animal-")})
    base = ["funny animals", "animals", "comedy", "roast", "try not to laugh", "funny", "cute animals", "animal fails",
            "stop scrolling", "commentary", "funny videos"]
    return (animals + base)[:25]


def _used_hook(folder: Path) -> dict:
    """The hook variant actually used in this video (bumpers_used.json); falls back to the configured one."""
    p = Path(folder) / "bumpers_used.json"
    if p.exists():
        h = json.loads(p.read_text(encoding="utf-8")).get("hook")
        if h:
            return h
    hk = bumpers.config()["hook"]
    first = hk["lines"][0]
    return {"clip_id": hk["clip_id"], "first_line": first["text"] if isinstance(first, dict) else first}


def package(kind: str, folder: Path, clip_ids: list[int]) -> dict:
    """kind: 'episode' | 'short'. Writes thumbnail.jpg, thumbnail_prompt.txt, packaging.json into `folder`."""
    folder = Path(folder)
    layout = "wide" if kind == "episode" else "short"
    ov_path = folder / "packaging_override.json"
    ov = json.loads(ov_path.read_text(encoding="utf-8")) if ov_path.exists() else {}
    analyses = {cid: _analysis(cid) for cid in clip_ids}
    best = max(clip_ids, key=lambda i: analyses[i]["funny_score"])
    if kind == "episode" and not ov.get("thumb_clip"):
        best = _used_hook(folder)["clip_id"]  # thumbnail text comes from the hook, so show the hook's animal
    elif ov.get("thumb_clip"):
        best = int(ov["thumb_clip"])
    analyses.setdefault(best, _analysis(best))
    cats = [a["category"] for a in analyses.values()]
    ch = channel()
    nclips = len(clip_ids)
    if kind == "episode":
        meta = json.loads((folder / "episode.json").read_text(encoding="utf-8"))
        mins = max(round(meta["duration"] / 60), 1)
        hook_line = bumpers.config()["hook"]["lines"][0]["text"] if isinstance(bumpers.config()["hook"]["lines"][0], dict) \
            else bumpers.config()["hook"]["lines"][0]
        thumb_text = ov.get("thumb_text") or _short_text(hook_line, 7)
        title = ov.get("title") or f"{_short_text(hook_line, 8).title()} + {nclips - 1} More Animals Roasting YOU {ch['title_suffix']}"
        hook = ov.get("hook") or "These animals have notes on your life. Watch till the end."
    else:
        meta = json.loads((folder / "short.json").read_text(encoding="utf-8"))
        first = meta["title"].replace("#Shorts", "").strip()
        thumb_text = ov.get("thumb_text") or _short_text(first, 6)
        title = ov.get("title") or f"{first.rstrip()} {ch['short_title_suffix']}"
        if "#shorts" not in title.lower():
            title += " #Shorts"
        hook = ov.get("hook") or first
    tags = ov.get("tags") or _tags(cats)
    pinned = ov.get("pinned_comment") or ("Which animal is YOU? Comment below and I will judge you honestly. "
                                            "Like if you got roasted. " + ch["subscribe_line"])
    thumb = make_thumbnail(best, thumb_text, layout, folder / "thumbnail.jpg")
    a = analyses[best]
    prompt = (
        f"Create a {'16:9 YouTube thumbnail, 1280x720' if layout == 'wide' else '9:16 YouTube Shorts cover, 1080x1920'}. "
        f"Subject: {a['summary']} Make the animal's face/pose large and expressive, shallow depth of field, bright saturated "
        f"colors, high contrast, clean background. Overlay huge bold text \"{thumb_text.upper()}\" (first line yellow, rest white, "
        "thick black outline) in the lower third, nothing covering the animal's face. Add a small red plate top-left reading STOP SCROLLING with a yellow strip under it reading ANIMALS ROAST YOU (the channel brand). Playful, teasing mood, no other logos, "
        "no real people, no watermarks. " + (ov.get("thumb_prompt_extra") or ""))
    (folder / "thumbnail_prompt.txt").write_text(prompt.strip() + "\n", encoding="utf-8")
    pkg = {"kind": kind, "title": title, "thumbnail": "thumbnail.jpg", "thumbnail_text": thumb_text, "thumbnail_source_clip": best,
           "tags": tags, "pinned_comment": pinned, "hook": hook, "category": "Comedy", "privacy": "UNLISTED",
           "made_for_kids": False, "title_len": len(title)}
    if len(title) > 100:
        pkg["warning"] = "title over 100 chars (YouTube limit)"
    (folder / "packaging.json").write_text(json.dumps(pkg, indent=2, ensure_ascii=False), encoding="utf-8")
    # keep description header in sync with the title / pinned comment
    d = folder / "description.txt"
    if d.exists():
        body = d.read_text(encoding="utf-8")
        if "About this channel" not in body:
            body = "About this channel: " + ch["pitch"] + chr(10) + " ".join(ch["hashtags"]) + chr(10) + chr(10) + body
        if "Pinned comment:" not in body:
            body += "\n\nPinned comment (post this first):\n" + pinned + "\n\nTags: " + ", ".join(tags) + "\n"
        d.write_text(fit_description(body), encoding="utf-8")
    return pkg


def fit_description(body: str, limit: int = 4900) -> str:
    """YouTube allows 5000 bytes. Long episodes overflow with 40+ full-URL credits: compact them to 'creator (site)' lists.
    Music credits (CC-BY attribution) are never shortened."""
    import re
    if len(body.encode("utf-8")) <= limit or "Clip credits:" not in body:
        return body
    head, rest = body.split("Clip credits:", 1)
    sep = "\n\nMusic credits:"
    block, tail = rest.split(sep, 1) if sep in rest else (rest, "")
    names = []
    for ln in block.splitlines():
        m = re.match(r"- Video by (.+?) on (\w+)", ln)
        if m and f"{m[1]} ({m[2]})" not in names:
            names.append(f"{m[1]} ({m[2]})")
    out = head + "Clip credits (Pexels/Pixabay, free licence): " + ", ".join(names)
    if tail:
        out += sep + tail
    for width in (40, 30, 22):   # still too long: shorten the chapter titles (timestamps stay exact)
        if len(out.encode("utf-8")) <= limit:
            break
        out = re.sub(r"^(\d+:\d\d .+? - )(.+)$", lambda m: m[1] + m[2][:width].rstrip(" ,.-"), out, flags=re.M)
    return out


def repackage(folder: str) -> dict:
    f = Path(folder)
    if (f / "episode.json").exists():
        return package("episode", f, json.loads((f / "episode.json").read_text(encoding="utf-8"))["clips"])
    if (f / "short.json").exists():
        return package("short", f, json.loads((f / "short.json").read_text(encoding="utf-8"))["clips"])
    raise SystemExit("folder has no episode.json/short.json")
