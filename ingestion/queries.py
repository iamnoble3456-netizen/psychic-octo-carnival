"""Smarter clip sourcing: metadata pre-filter, a species x behaviour query bank that rotates, yield logging per query/source
and a cheap motion triage. Pure helpers are unit-tested; DB helpers use the ingest_log table."""
import re
import subprocess
import time
from pathlib import Path

from config import settings as S

SPECIES = ["goat", "duck", "monkey", "cat", "dog", "puppy", "kitten", "hamster", "rabbit", "horse", "cow", "pig", "parrot", "otter",
           "penguin", "panda", "fox", "squirrel", "capybara", "llama", "sheep", "owl", "raccoon", "seal", "hedgehog", "goose",
           "chicken", "donkey", "alpaca", "meerkat", "koala", "sloth", "deer", "bunny"]
BEHAVIORS = ["funny", "stares at camera", "playing", "falls", "steals food", "eating", "running", "jumping", "sleeping", "tries to climb",
             "makes noise", "surprised"]
# words that signal people, brands or text overlays: the clip would fail the safety pass anyway
BLACKLIST = ("woman", "women", "man", "men", "girl", "boy", "child", "children", "people", "person", "family", "farmer", "logo", "watermark",
             "intro", "template", "lower third", "animation", "cartoon", "3d", "render")
MAX_SEC = 45


def ok_meta(duration: float | None, height: int | None, text: str = "", min_sec: float | None = None, min_height: int = 1080) -> tuple[bool, str]:
    """Pre-download filter from API metadata. Unknown values pass (the later gates still apply)."""
    lo = S.MIN_CLIP_SEC if min_sec is None else min_sec
    if duration is not None and not (lo <= duration <= MAX_SEC):
        return False, f"duration {duration:.0f}s outside {lo:.0f}-{MAX_SEC}s"
    if height is not None and height < min_height:
        return False, f"height {height} < {min_height}"
    t = text.lower().replace("-", " ").replace("_", " ")
    bad = next((w for w in BLACKLIST if re.search(rf"\b{re.escape(w)}\b", t)), None)
    if bad:
        return False, f"blacklisted word '{bad}'"
    return True, ""


def species_of(title: str) -> str:
    t = title.lower()
    return next((s for s in SPECIES if re.search(rf"\b{s}s?\b", t)), "other")


def plan_queries(library_titles: list[str], done: set[tuple[str, str]], k: int = 8) -> list[tuple[str, str]]:
    """Next (query, why) suggestions: least-represented species first, then behaviours not yet tried for that species.
    `done` = {(species, behaviour)} already searched with usable results (or exhausted)."""
    counts = {s: 0 for s in SPECIES}
    for t in library_titles:
        counts[species_of(t)] = counts.get(species_of(t), 0) + 1
    out = []
    for sp in sorted(SPECIES, key=lambda s: (counts[s], s)):
        for b in BEHAVIORS:
            if (sp, b) not in done:
                out.append((f"{sp} {b}", f"{sp}: {counts[sp]} in library"))
                break
        if len(out) >= k:
            break
    return out


def log(c, source: str, query: str, page: int, found: int, new: int, verified: int, held: int):
    c.execute("INSERT INTO ingest_log(ts,source,query,page,found,new,verified,held) VALUES(?,?,?,?,?,?,?,?)",
              (time.time(), source, query, page, found, new, verified, held))
    c.commit()


def yield_by_source(c) -> list[dict]:
    """Per source: queries, candidates found, new clips kept, verified and held; plus the verified share."""
    out = []
    for r in c.execute("SELECT source, COUNT(*) q, SUM(found) found, SUM(new) new, SUM(verified) ver, SUM(held) held FROM ingest_log GROUP BY source"):
        d = dict(r)
        d["verified_share"] = round(d["ver"] / d["new"], 2) if d["new"] else 0.0
        out.append(d)
    return out


def done_pairs(c) -> set[tuple[str, str]]:
    """(species, behaviour) combos already searched. A search that gave nothing new counts as exhausted too."""
    out = set()
    for r in c.execute("SELECT DISTINCT query FROM ingest_log"):
        q = r["query"]
        sp = species_of(q)
        for b in BEHAVIORS:
            if q.lower().endswith(b):
                out.add((sp, b))
    return out


def motion_score(path: str, seconds: float = 30.0) -> float:
    """0..1: share of sampled frame pairs (2 fps, tiny grayscale) that visibly changed. ~0 = near-static clip."""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-t", f"{seconds}", "-i", str(path), "-vf", "fps=2,scale=64:36,format=gray",
                        "-f", "rawvideo", "-"], capture_output=True)
    buf = np.frombuffer(r.stdout, dtype=np.uint8)
    n = len(buf) // (64 * 36)
    if n < 3:
        return 0.0
    fr = buf[:n * 64 * 36].reshape(n, 64 * 36).astype(np.int16)
    diffs = np.abs(np.diff(fr, axis=0)).mean(axis=1)
    return float((diffs > 2.5).mean())


def triage(row, motion: float | None = None) -> tuple[str, str]:
    """('keep'|'reject', reason) from cheap measurements: too short, near-static, or people/brand words in the title."""
    if (row["duration"] or 0) < S.MIN_CLIP_SEC:
        return "reject", f"too short ({row['duration']:.0f}s)"
    ok, why = ok_meta(None, None, row["title"] or "")   # long clips are fine: analysis picks the best cut
    if not ok:
        return "reject", why
    m = motion_score(row["path"]) if motion is None else motion
    if m < 0.15:
        return "reject", f"near-static (motion {m:.2f})"
    return "keep", f"motion {m:.2f}"
