"""Niches = named video types. The human says "I need 5 niche a"; the agent runs `python cli.py niche a --count 5`.
Each niche is an entry in config/niches.json with a builder module that exposes make(count). Niche A is the "What's the difference?" teacher Short."""
import importlib
import json

from config import settings as S

CFG = S.ROOT / "config" / "niches.json"


def all_niches() -> dict:
    return json.loads(CFG.read_text(encoding="utf-8"))


def load(key: str) -> dict:
    key = key.strip().lower()
    alln = all_niches()
    if key not in alln:
        raise SystemExit(f"unknown niche '{key}' (have: {', '.join(sorted(alln))})")
    return {"key": key, **alln[key]}


def builder(key: str):
    return importlib.import_module(load(key)["builder"])
