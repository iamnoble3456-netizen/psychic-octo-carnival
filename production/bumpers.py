"""Hook (cold open) and CTA bumpers. Variants live in config/bumper_pool.json (config/bumpers.json is the one-variant fallback).
`pick` rotates through the pool, least recently used first, so consecutive videos never open or close the same way."""
import json
import time
from pathlib import Path

from commentary import voice
from config import settings as S
from db import store
from production import render

CFG = S.ROOT / "config" / "bumpers.json"
POOL = S.ROOT / "config" / "bumper_pool.json"
KINDS = ("hook", "cta", "short_cta")


def config() -> dict:
    return json.loads(CFG.read_text(encoding="utf-8"))


def pool(name: str) -> list[dict]:
    if POOL.exists():
        p = json.loads(POOL.read_text(encoding="utf-8")).get(name)
        if p:
            return p
    return [config()[name]]


def reserved_clip_ids() -> set[int]:
    ids = {b["clip_id"] for b in config().values()}
    for n in KINDS:
        ids |= {v["clip_id"] for v in pool(n)}
    return ids


def order_by_recency(n: int, history: list[int]) -> list[int]:
    """Variant indexes, never-used first, then least recently used first. `history` = used indexes, oldest to newest."""
    last = {i: k for k, i in enumerate(history)}
    return sorted(range(n), key=lambda i: (last.get(i, -1), i))


def pick(name: str, c=None) -> int:
    c = c or store.conn()
    hist = [r["idx"] for r in c.execute("SELECT idx FROM bumper_history WHERE kind=? ORDER BY id", (name,))]
    return order_by_recency(len(pool(name)), hist)[0]


def record(name: str, idx: int, folder: str):
    c = store.conn()
    c.execute("INSERT INTO bumper_history(kind,idx,folder,ts) VALUES(?,?,?,?)", (name, idx, str(folder), time.time()))
    c.commit()


def rdir(name: str, idx: int, custom: bool = False) -> Path:
    return S.WORK / "render" / f"_{name}_{idx}{'x' if custom else ''}"


def build(name: str, layout: str = "wide", idx: int | None = None, lines: list | None = None) -> dict:
    """Render one bumper variant. `lines` (optional) replaces the variant's lines, e.g. a hook written for this video.
    Returns {path, idx, clip_id, dir, lines(voiced), first_line}."""
    idx = pick(name) if idx is None else idx
    b = dict(pool(name)[idx])
    c = store.conn()
    clip = c.execute("SELECT path FROM clips WHERE id=?", (b["clip_id"],)).fetchone()
    d = rdir(name, idx, custom=bool(lines))
    src_lines = [dict(l) for l in (lines or b["lines"])]
    voiced, problems = voice.voice_lines(src_lines, d, b["dur"])
    if problems:
        raise SystemExit(f"bumper {name}[{idx}] timing problems: {problems}")
    path = render.render_segment(clip["path"], b["start"], b["dur"], voiced, d, layout, loop=b.get("loop", False))
    return {"path": path, "idx": idx, "clip_id": b["clip_id"], "dir": d, "lines": voiced, "first_line": voiced[0]["text"]}
