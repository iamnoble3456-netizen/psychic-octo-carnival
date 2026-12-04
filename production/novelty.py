"""Novelty guard: a new episode/Short must not repeat clips, commentary, hook or CTA of any queued/posted video.
Pure helpers (unit-tested). `check` returns {"fail": [...], "warn": [...]}; callers refuse to build/ship on any fail."""
import json
import re
from pathlib import Path
from datetime import datetime, timedelta

from config import settings as S

NGRAM = 4


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", text.lower().replace("-", " ")).strip()


def _words(text: str) -> list[str]:
    return norm(text).split()


def _grams(text: str, n: int = NGRAM) -> set[tuple]:
    w = _words(text)
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def line_overlap(a: str, b: str) -> bool:
    """True if two lines are the same line (short ones: exact) or share a 4-word run (longer ones)."""
    if norm(a) == norm(b):
        return True
    return bool(_grams(a) & _grams(b))


def prior_posts(c, folder: str | None = None, window_days: int | None = None, now: datetime | None = None) -> list[dict]:
    """Queued/posted videos (any kind) that count against reuse. A scheduled post older than the window is ignored."""
    now = now or datetime.now().astimezone()
    out = []
    for r in c.execute("SELECT * FROM posts WHERE state!='FAILED'"):
        if folder and r["folder"] == folder:
            continue
        if window_days and r["scheduled_at"]:
            try:
                if datetime.fromisoformat(r["scheduled_at"]) < now - timedelta(days=window_days):
                    continue
            except ValueError:
                pass
        out.append(dict(r))
    return out


def used_clip_ids(c, folder: str | None = None, window_days: int | None = None) -> set[int]:
    used = set()
    for r in prior_posts(c, folder, window_days):
        used |= set(json.loads(r["clip_ids"]))
    return used


def _clip_lines(cid: int) -> list[str]:
    p = S.WORK / "render" / f"{cid:04d}" / "voiced.json"
    if not p.exists():
        return []
    try:
        return [l["text"] for l in json.loads(p.read_text(encoding="utf-8")).get("lines", [])]
    except Exception:
        return []


def prior_lines(c, folder: str | None = None) -> list[tuple[str, str]]:
    """(video label, line text) for every earlier video: clip lines plus its saved lines.json (hook/CTA included)."""
    out = []
    for r in prior_posts(c, folder):
        label = f"{r['kind']} #{r['id']}"
        for cid in json.loads(r["clip_ids"]):
            out += [(label, t) for t in _clip_lines(cid)]
        q = Path(r["folder"]) / "lines.json"
        p = q if q.exists() else None
        if p:
            out += [(label, t) for t in json.loads(p.read_text(encoding="utf-8")).get("lines", [])]
    return out


def check(c, clip_ids: list[int], lines: list[str], hook: str = "", title: str = "", folder: str | None = None,
          window_days: int | None = None) -> dict:
    """fail: clip reuse, identical hook. warn: repeated or near-identical lines, identical title."""
    fail, warn = [], []
    if window_days is None:
        try:
            window_days = json.loads((S.ROOT / "config" / "schedule.json").read_text(encoding="utf-8"))["caps"]["clip_reuse_days"]
        except Exception:
            window_days = 30
    dup = sorted(set(clip_ids) & used_clip_ids(c, folder, window_days))
    if dup:
        fail.append(f"clips already used in another queued/posted video: {dup}")
    prior = prior_lines(c, folder)
    seen = set()
    for t in lines:
        for label, pt in prior:
            if line_overlap(t, pt) and (norm(t), label) not in seen:
                seen.add((norm(t), label))
                warn.append(f"line repeats {label}: {t!r}")
                break
    if hook:
        for label, pt in prior:
            if norm(hook) == norm(pt):
                fail.append(f"hook identical to {label}: {hook!r}")
                break
    if title:
        for r in prior_posts(c, folder):
            if norm(r["title"] or "") == norm(title):
                warn.append(f"title identical to {r['kind']} #{r['id']}")
    own = [norm(t) for t in lines]
    for i, t in enumerate(own):
        if t and t in own[:i]:
            warn.append(f"line used twice in this video: {lines[i]!r}")
    return {"fail": fail, "warn": warn}
