"""Video formats (roast, ranking, compare, funny) as data in config/formats.json, selected by a brief.
A brief is a small JSON the agent writes from the human's chat request; with no brief the default `roast` format runs.
Pure helpers here are unit-tested; director.assemble applies them."""
import json
from pathlib import Path

from config import settings as S

CFG = S.ROOT / "config" / "formats.json"
DEFAULT = "roast"
MUSIC_GAIN = {"default": 1.0, "low": 0.5, "none": 0.0}


def load(name: str | None = None) -> dict:
    allf = json.loads(CFG.read_text(encoding="utf-8"))
    name = name or DEFAULT
    if name not in allf:
        raise SystemExit(f"unknown format '{name}' (have: {', '.join(allf)})")
    return {"name": name, **allf[name]}


def load_brief(path: str | None) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8")) if path else {}


def audio_policy(brief: dict, fmt: dict) -> dict:
    """Merge the format's audio defaults with the brief's own request (the brief wins). music: default | low | none."""
    a = {**fmt["audio"], **(brief.get("audio") or {})}
    if a["music"] not in MUSIC_GAIN:
        raise SystemExit(f"audio.music must be one of {list(MUSIC_GAIN)}")
    a["music_gain"] = S.BGM_GAIN * MUSIC_GAIN[a["music"]]
    return a


def score_of(cand: dict, brief: dict) -> float:
    """Rating shown on a ranking card: the brief's own score for this clip, else the analysis funny_score (0-10)."""
    s = (brief.get("ranking") or {}).get("scores", {})
    return float(s.get(str(cand["row"]["id"]), cand["score"]))


def order(cands: list[dict], fmt: dict, brief: dict, arrange_fn) -> list[dict]:
    """countdown = lowest score first, the winner last (#N ... #1). Otherwise the default arrangement."""
    if fmt["order"] == "countdown":
        return sorted(cands, key=lambda x: (score_of(x, brief), x["row"]["id"]))
    return arrange_fn(cands)


def card_text(style: str, i: int, n: int, score: float | None = None) -> str:
    """On-screen card for the i-th item (0-based) of n. rank: '#3  7.5/10' counting down; letter: 'A', 'B'..."""
    if style == "rank":
        return f"#{n - i}" + (f"  {score:g}/10" if score is not None else "")
    if style == "letter":
        return f"Contender {chr(65 + i)}"
    return ""


def make_cards(style: str, seg_starts: list[float], seg_durs: list[float], scores: list[float]) -> list[dict]:
    """seg_starts/durs/scores are for the clip segments only (hook and outro excluded). Card shows for the first 3.5 s of each."""
    if style == "none":
        return []
    n = len(seg_starts)
    return [{"start": s, "dur": min(3.5, d), "text": card_text(style, i, n, scores[i])} for i, (s, d) in enumerate(zip(seg_starts, seg_durs))]
