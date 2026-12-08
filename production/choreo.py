"""Choreography for the long-form (style >= 2): which pose each character takes, line by line, and how the listener reacts.

The human (2026-12-08): "Why don't I see the new poses active in the renders?" and "Neither character should ever freeze while the
other talks." Before this module the lecture cycled 8 of the prof's 17 old sprites, and in a duo bit the listener stood in `idle`.

Rules
- A speaking character only takes poses that lip-sync (profpose.talks / Marie's rig mouth); reaction-only poses (hand over the mouth,
  head turned, mouth drawn as the expression) are used while that character is silent.
- A line's words pick the first pose (CUES): "One. / Two. / Three." -> counting fingers, "you" -> pointing at the viewer, a source or a
  definition -> the book, a deadline -> the watch, a question -> shrug / chin ... then an emotion pool, then the general pool. A line's
  own `pose` always wins.
- The pose changes every `cadence` s (1.7 s for style 2), never the same pose twice in a row, rotated from a seed per line so two
  lines with the same words still move differently.
- Silent beats between two lines (>= REACT_GAP) get a reaction (nod, adjust glasses, shock, chin rub, ...), chosen from the line that
  was just said, so he is never a statue in a pause either.
- The listener in a duo bit reacts to the speaker's line all the time: sceptical, amused, impatient, convinced, getting ready to
  interrupt (LISTEN_*), changing every cadence s; on the speaker's punchline (`act`, "!" or a laugh word) the listener reacts big.
"""
from __future__ import annotations

import re
import zlib
from functools import lru_cache

CADENCE = 1.7                 # s between pose changes in style 2 (the human: something visibly changes every 1.5-2 s)
REACT_GAP = 0.45              # s of silence between two lines that gets a reaction pose

# ---------------------------------------------------------------- the prof while he talks
CUES = [  # (regex on the line, poses in order of preference); the first rule that matches gives the line's first poses
    (r"^\s*one\b|\bfirst\b", ["count1", "finger_up"]),
    (r"^\s*two\b|\bsecond\b", ["count2"]),
    (r"^\s*three\b|\bthird\b|\bthree (signs|things|words|lines)\b", ["count3"]),
    (r"\b(dictionary|defines?|definition|describes?|fact sheet|says|according to|calls?|source|apa|nhs|nimh|who|study|research)\b",
     ["book_show", "book_read", "book_page", "finger_up"]),
    (r"\b(deadline|late|minutes?|hours?|clock|time|five past|noon|3 a\.m\.)\b", ["watch_check", "point_viewer"]),
    (r"\b(you|your|you're|you've)\b", ["point_viewer", "wink_thumb", "idle_lean"]),
    (r"\b(not|never|myth|wrong|mistake|careful|but)\b", ["stern", "finger_up", "steeple"]),
    (r"\b(good news|great|best|love|help|works?)\b", ["wink_thumb", "cheer", "nod"]),
    (r"\b(glasses|look closely|detail|key)\b", ["clean_glasses", "no_glasses", "finger_up", "steeple"]),
    (r"\b(picture (it|this)|imagine|story|sit down|once upon)\b", ["sit_explain", "sit"]),
    (r"\?\s*$", ["shrug", "think2", "finger_up"]),
]
EMOTION = {
    "serious": ["stern", "steeple", "behind_back", "finger_up", "arms_crossed", "no_glasses"],
    "curious": ["think2", "finger_up", "idle_lean", "book_read", "think"],
    "excited": ["cheer", "jump_3", "point_viewer", "wink_thumb", "dance_2", "dance_1"],
    "surprised": ["jump_1", "stumble_1", "point_viewer", "shrug"],
    "warm": ["wink_thumb", "nod", "idle_lean", "explain", "drink_hold"],
    "calm": ["explain", "steeple", "hands_hips", "behind_back", "point_down"],
}
GENERAL = ["explain", "steeple", "finger_up", "explain2", "hands_hips", "point_down", "idle_lean", "behind_back", "think2",
           "arms_crossed", "nod", "book_show", "point_viewer", "shrug", "idle", "grip"]
# reaction beats in his own pauses (reaction-only poses are fine: he is silent)
REACT = {
    "surprised": ["shock", "adjust_glasses", "jump_2", "stumble_5"],
    "serious": ["adjust_glasses", "facepalm", "nod", "sad"],
    "warm": ["laugh", "hand_heart", "nod"],
    "excited": ["cheer", "jump_2", "salute", "wave_big"],
    "curious": ["listen", "think", "adjust_glasses"],
    "calm": ["nod", "adjust_glasses", "think2", "clean_glasses", "clip_read"],
}
# a silent beat that fits the words just said wins over the emotion pool (reaction-only poses are fine: he is not speaking)
REACT_CUES = [
    (r"\b(coffee|caffeine|tea|mug|cups?)\b", ["mug_sip", "mug_hot"]),
    (r"\b(tired|sleep|asleep|exhaust\w*|burnout|bored|boring)\b", ["yawn"]),
    (r"\b(dust|allerg\w*|cold|flu|sneez\w*|pollen)\b", ["sneeze"]),
    (r"\b(list|lists|signs?|symptoms?|checklist|steps?)\b", ["clip_tick", "clip_read"]),
    (r"\b(bye|see you|next class)\b", ["bow_2", "wave_big"]),
]
SIT = ["sit_explain", "sit"]      # a story told on the stool: the stool stays for the whole line, then he gets up

# ---------------------------------------------------------------- the listener in a duo bit
# Marie listening to the prof
M_LISTEN = {
    "sceptical": ["arms_crossed", "stern", "hands_hips", "think2"],
    "amused": ["giggle", "laugh", "wink_thumb", "clap"],
    "impatient": ["late_tap", "watch_tap", "hands_hips", "arms_crossed"],
    "interrupt": ["finger_up", "count1", "talk_hands"],
    "convinced": ["thumbs_up", "listen", "think", "hand_heart"],
    "shocked": ["shock", "facepalm", "adjust_glasses"],
}
# the prof listening to Marie
P_LISTEN = {
    "sceptical": ["arms_crossed", "think2", "stern", "hands_hips"],
    "amused": ["laugh", "wink_thumb", "nod"],
    "caught": ["adjust_glasses", "shock", "stumble_1", "facepalm", "stumble_4"],
    "defend": ["finger_up", "count1", "steeple"],
    "convinced": ["nod", "listen", "think", "salute"],
}
FUNNY = re.compile(r"(\!|\bha\b|\bjoke\b|\blate\b|\bdinner\b|\bages\b|\bdear\b)", re.I)


def _seed(*parts) -> int:
    return zlib.crc32("|".join(str(p) for p in parts).encode())


def _rot(seq: list[str], k: int) -> list[str]:
    if not seq:
        return seq
    k %= len(seq)
    return seq[k:] + seq[:k]


def _uniq(seq):
    out = []
    for p in seq:
        if p not in out:
            out.append(p)
    return out


@lru_cache(maxsize=1)
def _prof_talks() -> frozenset:
    from production import profpose
    return frozenset(p for p in profpose.names() if profpose.talks(p))


@lru_cache(maxsize=1)
def _prof_all() -> frozenset:
    from production import profpose
    return frozenset(profpose.names())


@lru_cache(maxsize=1)
def _marie_talks() -> frozenset:
    from production import rig
    return frozenset(k for k, v in rig.rig("marie")["poses"].items() if v.get("mouth"))


@lru_cache(maxsize=1)
def _marie_all() -> frozenset:
    from production import rig
    return frozenset(rig.rig("marie")["poses"])


def cue_poses(text: str) -> list[str]:
    t = text.lower()
    for rx, poses in CUES:
        if re.search(rx, t):
            return poses
    return []


def prof_line(l: dict, s: dict, j: int) -> list[str]:
    """The prof's poses for a line he speaks (cycled every CADENCE). All of them lip-sync."""
    talk = _prof_talks()
    first = [l["pose"]] if l.get("pose") else []
    if not first and cue_poses(l["say"]) == SIT:
        return [p for p in SIT if p in talk] or ["explain"]
    seq = first + cue_poses(l["say"]) + _rot(EMOTION.get(l.get("emotion", ""), []), _seed(l["say"]) % 3)
    seq += _rot(GENERAL, _seed(l["say"], j) % len(GENERAL))
    if s.get("type") == "outro":
        seq = ["wave", "wink_thumb", "point_viewer", "cheer", "wave2"]
    out = [p for p in _uniq(seq) if p in talk]
    return out or ["explain"]


def prof_react(prev: dict | None) -> str:
    """A pose for his silent beat after `prev` (reaction-only poses allowed)."""
    have = _prof_all()
    say = (prev or {}).get("say", "")
    if cue_poses(say) == SIT and not (prev or {}).get("pose"):
        return "sit_think" if _seed(say) % 2 else "sit_up"      # still on the stool thinking, or getting up
    for rx, poses in REACT_CUES:
        if re.search(rx, say.lower()):
            pool = [p for p in poses if p in have]
            if pool:
                return pool[_seed(say) % len(pool)]
    emo = (prev or {}).get("emotion") or ("surprised" if (prev or {}).get("say", "").rstrip().endswith("!") else "calm")
    pool = [p for p in REACT.get(emo, REACT["calm"]) if p in have] or ["nod"]
    return pool[_seed((prev or {}).get("say", "")) % len(pool)]


def mood(text: str, act: str | None = None) -> str:
    """How the listener takes a line."""
    t = text.lower()
    if act or FUNNY.search(text):
        return "amused"
    if re.search(r"\b(waiting|late|ages|minutes|still)\b", t):
        return "impatient"
    if re.search(r"\b(wrong|actually|no,|not quite|but)\b", t):
        return "sceptical"
    if re.search(r"\b(right|true|exactly|good point|of course)\b", t):
        return "convinced"
    return "sceptical" if len(t) > 60 else "convinced"


def listener(char: str, l: dict, k: int) -> str:
    """The listening character's pose for its k-th change during line l (silent: reaction-only poses allowed)."""
    m = mood(l.get("say", ""), l.get("act"))
    if char == "marie":
        pools, have = M_LISTEN, _marie_all()
        if m == "convinced" and k >= 2:
            m = "interrupt"                                   # a long line: she gets ready to cut in
    else:
        pools, have = P_LISTEN, _prof_all()
        if m == "amused":
            m = "caught" if k == 0 else "amused"              # her punchline catches him off guard first, then he laughs
        if m == "impatient":
            m = "defend"
    pool = [p for p in pools.get(m, pools["sceptical"]) if p in have] or ["idle"]
    return pool[(_seed(l.get("say", ""), char) + k) % len(pool)]


def marie_line(l: dict, k: int) -> str:
    """Marie's pose for her k-th change while she speaks (lip-sync poses only)."""
    talk = _marie_talks()
    seq = ([l["pose"]] if l.get("pose") else []) + _rot(["talk_hands", "explain", "explain2", "finger_up", "point", "hands_hips",
                                                         "shrug", "wink_thumb", "count1"], _seed(l["say"]) % 9)
    seq = [p for p in _uniq(seq) if p in talk] or ["explain"]
    return seq[k % len(seq)]
