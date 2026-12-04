"""Hook (cold open) and CTA (call to action) bumpers, defined in config/bumpers.json."""
import json
from pathlib import Path

from commentary import voice
from config import settings as S
from db import store
from production import render

CFG = S.ROOT / "config" / "bumpers.json"


def config() -> dict:
    return json.loads(CFG.read_text(encoding="utf-8"))


def reserved_clip_ids() -> set[int]:
    return {b["clip_id"] for b in config().values()}


def build(name: str, layout: str = "wide") -> Path:
    b = config()[name]
    c = store.conn()
    clip = c.execute("SELECT path FROM clips WHERE id=?", (b["clip_id"],)).fetchone()
    rdir = S.WORK / "render" / f"_{name}"
    lines, problems = voice.voice_lines([dict(l) for l in b["lines"]], rdir, b["dur"])
    if problems:
        raise SystemExit(f"bumper {name} timing problems: {problems}")
    return render.render_segment(clip["path"], b["start"], b["dur"], lines, rdir, layout, loop=b.get("loop", False))
