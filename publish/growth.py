"""Weekly growth loop: tag posts, evaluate engagement, RECOMMEND a level change, estimate content runway.
Pure functions (unit-tested). This module never changes the level: only `cli.py level N`, run after the human writes 'approve' in chat."""
import json
import re
import statistics
from datetime import datetime, timedelta
from pathlib import Path

from config import settings as S

ANIMALS = ["puppy", "dog", "husky", "kitten", "cat", "monkey", "marmoset", "goat", "duck", "duckling", "goose", "hamster", "meerkat",
           "reindeer", "rooster", "rabbit", "horse", "cow", "pig"]
# starting thresholds; tune from the first two weeks of real data (L1 is the baseline, no changes in weeks 1-2)
PROMOTE = {"short": {"avg_view_pct": 70.0}, "episode": {"avg_view_pct": 40.0}, "like_rate": 0.03, "comment_rate": 0.002, "beat_share": 0.30}
DEMOTE_PCT, DEMOTE_VIEW_DROP = 50.0, 0.30
MIN_SHORTS, MIN_SUPPLY_DAYS = 7, 7
CLIPS_PER_SHORT, CLIPS_PER_EPISODE = 3, 15


def tag(title: str, kind: str, hour: int | None) -> dict:
    t = title.lower()
    animal = next((a for a in ANIMALS if re.search(rf"\b{a}s?\b", t)), "other")
    style = "roast" if re.search(r"\byou(r)?\b", t) else "plain"
    return {"animal": animal, "style": style, "kind": kind, "hour": hour}


def _rate(num, den):
    return (num / den) if den else 0.0


def week_stats(posts: list[dict], median_views: float) -> dict:
    """posts: [{views, likes, comments, avg_view_pct|None, subs_gained|None}]"""
    n = len(posts)
    views = sum(p["views"] for p in posts)
    pcts = [p["avg_view_pct"] for p in posts if p.get("avg_view_pct") is not None]
    return {"n": n, "views": views, "avg_view_pct": (sum(pcts) / len(pcts)) if pcts else None,
            "like_rate": _rate(sum(p["likes"] for p in posts), views), "comment_rate": _rate(sum(p["comments"] for p in posts), views),
            "subs": sum((p.get("subs_gained") or 0) for p in posts),
            "beat_share": _rate(sum(p["views"] >= 1.5 * median_views for p in posts), n) if median_views else 0.0}


def _qualifies(w: dict, kind: str = "short") -> bool:
    return (w["avg_view_pct"] is not None and w["avg_view_pct"] >= PROMOTE[kind]["avg_view_pct"] and w["like_rate"] >= PROMOTE["like_rate"]
            and w["comment_rate"] >= PROMOTE["comment_rate"] and w["beat_share"] >= PROMOTE["beat_share"])


def evaluate(posts: list[dict], level: int, supply_days: float, now: datetime, max_level: int = 3) -> dict:
    """posts: [{kind, published(datetime), views, likes, comments, avg_view_pct, subs_gained}] (newest snapshot, >=72 h old).
    Returns {recommendation: promote|demote|hold|insufficient_data, reasons: [...], weeks: [w_prev, w_last]}."""
    shorts = [p for p in posts if p["kind"] == "short"]
    w1 = [p for p in shorts if now - timedelta(days=14) <= p["published"] < now - timedelta(days=7)]
    w2 = [p for p in shorts if now - timedelta(days=7) <= p["published"] <= now]
    if supply_days < MIN_SUPPLY_DAYS and level > 1:
        return {"recommendation": "demote", "reasons": [f"content runway is {supply_days:.0f} days (< {MIN_SUPPLY_DAYS}): slow down until more clips are prepared"], "weeks": []}
    if len(w1) + len(w2) < MIN_SHORTS:
        return {"recommendation": "insufficient_data", "reasons": [f"{len(w1) + len(w2)} Shorts in the last 14 days (< {MIN_SHORTS}): keep collecting data"], "weeks": []}
    med = statistics.median(p["views"] for p in w1 + w2)
    s1, s2 = week_stats(w1, med), week_stats(w2, med)
    weeks = [s1, s2]
    if s1["avg_view_pct"] is None or s2["avg_view_pct"] is None:
        return {"recommendation": "hold", "reasons": ["no retention data (run cli.py auth --analytics): level changes need average view %"], "weeks": weeks}
    if level > 1 and s1["avg_view_pct"] < DEMOTE_PCT and s2["avg_view_pct"] < DEMOTE_PCT and s1["views"] and s2["views"] < (1 - DEMOTE_VIEW_DROP) * s1["views"]:
        return {"recommendation": "demote", "reasons": [f"two weeks under {DEMOTE_PCT:.0f}% average view and views down >{DEMOTE_VIEW_DROP:.0%}"], "weeks": weeks}
    if level < max_level and _qualifies(s1) and _qualifies(s2) and s2["subs"] >= s1["subs"]:
        return {"recommendation": "promote", "reasons": ["two qualifying weeks in a row (retention, likes, comments, outliers, subscribers not falling)"], "weeks": weeks}
    why = []
    for i, w in enumerate(weeks, 1):
        if not _qualifies(w):
            why.append(f"week {i}: avg view {w['avg_view_pct']:.0f}%, like rate {w['like_rate']:.1%}, comment rate {w['comment_rate']:.2%}, outlier share {w['beat_share']:.0%}")
    return {"recommendation": "hold", "reasons": why or ["subscribers fell week over week"], "weeks": weeks}


def runway_days(level_conf: dict, unposted_shorts: int, unposted_eps: int, unused_clips: int) -> float:
    """Days until we run out of finished or makeable content at the level's pace (an estimate: ~3 clips per Short, ~15 per episode)."""
    shorts_per_day = len(level_conf["short"]["times"])
    eps_per_week = len(level_conf["long"]["days"])
    short_days = (unposted_shorts + unused_clips // CLIPS_PER_SHORT) / shorts_per_day
    ep_days = 7 * (unposted_eps + unused_clips // CLIPS_PER_EPISODE) / eps_per_week
    return min(short_days, ep_days)


def rank(posts: list[dict]) -> dict:
    """Top / bottom 20 % by views plus averages per tag, for the 'more of / less of' list."""
    if not posts:
        return {"top": [], "bottom": [], "by_animal": {}}
    srt = sorted(posts, key=lambda p: -p["views"])
    k = max(1, len(srt) // 5)
    by = {}
    for p in posts:
        by.setdefault(p["tags"]["animal"], []).append(p["views"])
    return {"top": srt[:k], "bottom": srt[-k:], "by_animal": {a: round(sum(v) / len(v)) for a, v in sorted(by.items(), key=lambda kv: -sum(kv[1]) / len(kv[1]))}}


def write_report(path: Path, level: int, ev: dict, posts: list[dict], runway: float) -> Path:
    r = rank(posts)
    lines = [f"# Weekly report {datetime.now():%Y-%m-%d}", "", f"Level now: {level}   Content runway: {runway:.0f} days",
             f"**Recommendation: {ev['recommendation'].upper()}**", *[f"- {x}" for x in ev["reasons"]], ""]
    for i, w in enumerate(ev.get("weeks", []), 1):
        ap = "n/a" if w["avg_view_pct"] is None else f"{w['avg_view_pct']:.0f}%"
        lines.append(f"Week -{3 - i}: {w['n']} Shorts, {w['views']} views, avg view {ap}, likes {w['like_rate']:.1%}, comments {w['comment_rate']:.2%}, subs {w['subs']}")
    lines += ["", "## Best (more of this)"] + [f"- {p['title'][:60]} - {p['views']} views ({p['tags']['animal']})" for p in r["top"]]
    lines += ["", "## Worst (less of this)"] + [f"- {p['title'][:60]} - {p['views']} views ({p['tags']['animal']})" for p in r["bottom"]]
    lines += ["", "## Average views by animal"] + [f"- {a}: {v}" for a, v in r["by_animal"].items()]
    lines += ["", "The level changes only if the human writes 'approve' in chat (then: cli.py level N)."]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
