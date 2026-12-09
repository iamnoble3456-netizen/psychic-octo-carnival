"""Bank recycling for the Shorts niches (a, a1, a2), approved by the human 2026-12-08.

A bank row (pair or fact) may come back in a new video once COOLDOWN_DAYS have passed since it was last used, and never next to a row it
already shared a video with: the same combination is never shown twice. At 3 Shorts a week this halves the unique rows one year needs.
Rows recorded in used["pairs"] without a dated video (older used.json files) count as used today, so nothing comes back early.
"""
from __future__ import annotations

import datetime

COOLDOWN_DAYS = 182


def last_used(used: dict) -> dict[str, str]:
    """Row key -> ISO date of the latest video that used it."""
    out: dict[str, str] = {}
    for v in used.get("videos", []):
        d = str(v.get("date", ""))
        for k in v.get("pairs", []):
            if d > out.get(k, ""):
                out[k] = d
    return out


def blocked(used: dict, today: str) -> set[str]:
    """Keys that may NOT be used on `today`: used less than COOLDOWN_DAYS ago, or used with no date on record."""
    t = datetime.date.fromisoformat(today)
    last = last_used(used)
    out = set()
    for k in set(used.get("pairs", [])) | set(last):
        d = last.get(k)
        try:
            recent = d is None or (t - datetime.date.fromisoformat(d)).days < COOLDOWN_DAYS
        except ValueError:
            recent = True
        if recent:
            out.add(k)
    return out


def partners(used: dict) -> dict[str, set[str]]:
    """Row key -> the keys it already shared a video with."""
    out: dict[str, set[str]] = {}
    for v in used.get("videos", []):
        ks = list(v.get("pairs", []))
        for k in ks:
            out.setdefault(k, set()).update(x for x in ks if x != k)
    return out


def clash(key: str, chosen: list[str], part: dict[str, set[str]]) -> bool:
    """True when `key` already shared a video with one of the rows chosen for this video."""
    return bool(part.get(key, set()) & set(chosen))
