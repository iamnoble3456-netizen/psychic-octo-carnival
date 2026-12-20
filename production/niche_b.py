"""NICHE B: "Money myths" - Dr. Marie Curie-ous is the MAIN host (not a sidekick pop-in). The human says "I need N niche b";
the agent runs `python cli.py niche b --count N`. Per myth: the belief ("You think paying the minimum keeps you out of trouble.",
photo A, MYTH plaque in red) -> the truth (plaque flips to FACT in green, card A grows) -> the proof (photo B pops in, card B grows)
-> a one-line takeaway -> the video's own one-line sign-off. Same shape as Niche A1, but the subject is money (high CPM + long-form
potential) and Marie speaks every line with her Chatterbox/bf_emma voice (production/marie_host.py via diffshort.build_v2 host="marie").
Facts come ONLY from config/niche_b_facts.json: every row was checked against 2+ government / consumer sources (IRS, CFPB, FTC, HUD,
SEC), listed in meta.json and the description; nothing is AI-written. When the bank runs out, `make` says so. Education only - every
description carries "Not financial advice." Photos use the A2 concept-scene screen (no animal vision). NEVER queues or publishes."""
from __future__ import annotations

import datetime
import json
import random
import re
from pathlib import Path

from config import settings as S
from production import cooldown, niche_a as N, niches

BANK = S.ROOT / "config" / "niche_b_facts.json"
BASE = S.WORK / "niche_b"
USED = BASE / "used.json"
SEG_MAX, TAKE_MAX = 70, 62
NUM = {1: ("One", "one"), 2: ("Two", "two"), 3: ("Three", "three"), 4: ("Four", "four"), 5: ("Five", "five")}
SPEEDS = {"hook": 1.0, "setup": 1.05, "fact": 1.05, "joke": 1.0, "outro": 1.05}      # calm, like A1 (money is serious)
MUSIC_GAIN = 0.0                      # Niche B has NO background music (the human, 2026-12-16): voice and sfx only
DISCLAIMER = "Not financial advice. Education only; check the sources yourself."
HOOK_TOKENS = re.compile(r"\{(?!(?:n|N)\})[^}]*\}")


# ---- facts ---------------------------------------------------------------------------------------------------------------------
def fits_captions(text: str, sizes=None) -> bool:
    """True when the line can be shown as clean captions: one to three pieces that each fit two lines."""
    from production import diffshort as D
    sizes = sizes or D.CAP_SIZES
    parts, _ = D.caption_plan(text, max(2.0, len(text) / 13), sizes)
    return len(parts) <= 3 and all(D.layout(x, sizes) is not None for x in parts)


def bank() -> list[dict]:
    return json.loads(BANK.read_text(encoding="utf-8"))


def fact_key(f: dict) -> str:
    return N.pair_key(f)


def validate_fact(f: dict) -> list[str]:
    """Problems that would make the video wrong or ugly (empty = fine): every spoken line fits two caption lines, the claim was checked
    and has at least two sources, the names are short and the words are clean."""
    bad = [f"missing {k}" for k in ("a", "b", "qa", "qb", "trait_a", "trait_b", "belief", "truth", "proof")
           if not isinstance(f.get(k), str) or not f[k].strip()]
    if bad:
        return bad
    if N.slug(f["a"]) == N.slug(f["b"]):
        bad.append("a and b are the same topic")
    for k in ("a", "b"):
        if len(f[k].strip()) > N.NAME_MAX:
            bad.append(f"{k} name longer than {N.NAME_MAX} characters")
    for k in ("belief", "truth", "proof"):
        t = f[k].strip()
        if len(t) > SEG_MAX:
            bad.append(f"{k} too long ({len(t)} > {SEG_MAX})")
        if not t.endswith((".", "!", "?")):
            bad.append(f"{k} must end with punctuation")
        if not fits_captions(t):
            bad.append(f"{k} does not fit the captions")
    if not f["belief"].startswith("You"):
        bad.append("belief must speak to the viewer ('You think ...')")
    if f.get("checked") is not True:
        bad.append("not fact-checked (set checked only after reading the sources)")
    src = f.get("sources")
    if not isinstance(src, list) or len(src) < 2 or any(not (isinstance(u, str) and u.startswith("https://")) for u in src):
        bad.append("needs at least 2 https sources")
    if len({f["belief"], f["truth"], f["proof"]}) < 3:
        bad.append("belief, truth and proof must differ")
    if N.BANNED.search(" ".join(str(f[k]) for k in ("a", "b", "belief", "truth", "proof"))):
        bad.append("unsafe or off-brand word")
    return bad


def validate_cta(c: dict, facts: list[dict] | None = None) -> list[str]:
    """The Niche A rules for a sign-off plus this niche's takeaway line."""
    bad = N.validate_cta(c, facts if facts is not None else bank())
    t = c.get("takeaway") if isinstance(c, dict) else None
    if not isinstance(t, str) or not t.strip():
        return bad + ["missing takeaway"]
    if len(t) > TAKE_MAX:
        bad.append(f"takeaway too long ({len(t)} > {TAKE_MAX})")
    if not t.endswith((".", "!", "?")):
        bad.append("takeaway must end with punctuation")
    if not fits_captions(t):
        bad.append("takeaway does not fit the captions")
    if N.BANNED.search(t):
        bad.append("unsafe or off-brand word in the takeaway")
    words = lambda s: re.sub(r"[^a-z ]", "", s.lower()).split()
    lines = c.get("lines") or []
    if lines and isinstance(lines[0], (list, tuple)) and words(lines[0][0])[:3] == words(t)[:3]:
        bad.append("the takeaway and the first sign-off line start with the same words (it would be said twice in a row)")
    return bad


def validate_hook(h: str) -> list[str]:
    """A hook may use {n} / {N}; it must fit the big hook captions with any count."""
    from production import diffshort as D
    if HOOK_TOKENS.search(h):
        return ["unknown {token}"]
    bad = []
    for n in (2, 3):
        text = fill_hook(h, n)
        parts, _ = D.caption_plan(text, 3.0, D.HOOK_SIZES)
        if any(D.layout(x, D.HOOK_SIZES) is None for x in parts):
            bad.append(f"does not fit the hook captions with {n} myths")
    return bad


def fill_hook(h: str, n: int) -> str:
    big, small = NUM.get(n, (str(n), str(n)))
    return h.replace("{N}", big).replace("{n}", small)


def load_used() -> dict:
    try:
        u = json.loads(USED.read_text(encoding="utf-8"))
    except Exception:
        u = {}
    return {k: u.get(k, []) for k in ("pairs", "photos", "hooks", "ctas", "videos")}


def save_used(u: dict) -> None:
    BASE.mkdir(parents=True, exist_ok=True)
    USED.write_text(json.dumps(u, indent=1), encoding="utf-8")


def reset() -> None:
    """Forget which facts/photos/hooks/sign-offs were used (the fact bank is reusable)."""
    USED.unlink(missing_ok=True)


# ---- photos: an everyday money scene for each card -------------------------------------------------------------------------------
def prepare_pair(p: dict, img_dir: Path, taken: set[str], log=print) -> dict | None:
    """Pair dict for diffshort.build_v2 (with photos + credits), or None when no good concept photo exists. Money is conceptual:
    uses the A2 scene screen (fits / no text / no logo / no celebrity / not staged), not the animal vision check."""
    from production import niche_a2 as A2
    a, b = p["a"], p["b"]
    pa = A2.fetch_scene(a, p.get("qa") or a, img_dir / f"{N.slug(a)}.jpg", taken, log, allow_text=True)
    if not pa:
        log(f"  no usable photo for {a}")
        return None
    pb = A2.fetch_scene(b, p.get("qb") or b, img_dir / f"{N.slug(b)}.jpg", taken | {pa["id"]}, log, allow_text=True)
    if not pb:
        log(f"  no usable photo for {b}")
        return None
    flags = [f"{n}: photo not machine-verified ({x['why']}), eyeball it" for n, x in ((a, pa), (b, pb))
             if not x["checked"] or "text" in (x.get("why") or "")]
    return dict(a=a, b=b, a_img=pa["file"], b_img=pb["file"], fact_a=p.get("trait_a", ""), fact_b=p.get("trait_b", ""), joke="",
                credits=[pa["credit"], pb["credit"]], flags=flags, photo_ids=[pa["id"], pb["id"]], key=N.pair_key(p))


# ---- the video -----------------------------------------------------------------------------------------------------------------
def timeline(pairs: list[dict], hook: str, cta: dict | None = None) -> list[dict]:
    """Items for diffshort.build_v2: hook (title beat, no photos), then per myth belief -> truth -> proof, a takeaway, the bell and the sign-off.
    Marie is the host (host="marie" in build_v2): no pop-in flag; she speaks every line."""
    from production import diffshort as D
    n = len(pairs)
    cta = cta or {}
    out = [dict(text=fill_hook(hook, n), kind="hook", show="ab", pose="idle", raw_pose=True, pair=0,       # photos in place on frame 0
                plaque=dict(label="MONEY MYTH CHECK", big=f"{n} MYTHS", tone="gold", pop=True))]
    for i, p in enumerate(pairs):
        label = f"MYTH {i + 1} OF {n}"
        out.append(dict(text=p["belief"], kind="setup", show="a", pose="explain", raw_pose=True, pair=i, card=True,
                        plaque=dict(label=label, big="MYTH", tone="red", pop=True)))
        out.append(dict(text=p["truth"], kind="fact", show="a", pose="left", pair=i, sfx="hit",
                        plaque=dict(label=label, big="FACT", tone="green", pop=True)))
        out.append(dict(text=p["proof"], kind="fact", show="ab", pose="right", pair=i, card=True,
                        plaque=dict(label=label, big="FACT", tone="green", pop=False)))
    if cta.get("takeaway"):
        out.append(dict(text=cta["takeaway"], kind="setup", show="ab", pose="explain", raw_pose=True, pair=n - 1))
    return out + D.outro_items(pairs, cta)


def make_title(n: int) -> str:
    return f"{NUM.get(n, (str(n),))[0]} Money Myths You Still Believe | STOP SCROLLING"


def _description(hook: str, pairs: list[dict]) -> str:
    lines = [hook, "", DISCLAIMER, ""]
    for p in pairs:
        lines += [f"MYTH: {p['belief']}", f"FACT: {p['truth']} {p['proof']}", "Sources: " + " ".join(p["sources"]), ""]
    lines += ["Photo credits:"] + [c for p in pairs for c in p["credits"]] + ["", "#shorts #money #facts #mythbusting"]
    return "\n".join(lines)


def plan_from(day: Path) -> list[list[str]]:
    """Fact keys of every video of an earlier run (read from its NN/meta.json), in video order: lets a rebuild reuse the same facts."""
    out = []
    for d in sorted(Path(day).iterdir()):
        m = d / "meta.json"
        if d.is_dir() and d.name.isdigit() and m.exists():
            out.append([q["key"] for q in json.loads(m.read_text(encoding="utf-8"))["pairs"]])
    return out


def _pick(items: list, recent: list, key, rng: random.Random):
    """One item that is not among the most recent half of the rotation."""
    seen = set(recent[-max(len(items) // 2, 1):])
    fresh = [x for x in items if key(x) not in seen] or items
    return rng.choice(fresh)


def make(count: int = 1, per_video: int | None = None, seed: int | None = None, log=print, plan: list[list[str]] | None = None,
         music_gain: float | None = None, hook: str | None = None) -> dict:
    """Build `count` Niche B review videos. Returns {'date', 'videos': [...], 'summary': path}. Nothing is queued or published.
    plan = explicit fact keys per video (see plan_from): those facts are used as given, ignoring the used list.
    music_gain overrides the bed level (0 = no BGM); hook overrides the spoken hook for every video in the run."""
    from production import diffshort as D
    cfg = niches.load("b")
    per = per_video or cfg["pairs_per_video"]
    rng = random.Random(seed)
    used = load_used()
    date = datetime.date.today().isoformat()
    day = BASE / date
    day.mkdir(parents=True, exist_ok=True)
    first = 1 + sum(1 for d in day.iterdir() if d.is_dir() and d.name.isdigit())
    if plan:
        count = len(plan)
    rows = bank()
    by_key = {fact_key(f): f for f in rows}
    gone = cooldown.blocked(used, date)
    pool = [f for f in rows if fact_key(f) not in gone and not validate_fact(f)]
    rng.shuffle(pool)
    planned = {k for v in plan for k in v} if plan else set()
    taken = set(used["photos"])
    part = cooldown.partners(used)
    hooks = [h for h in cfg["hooks"] if not validate_hook(h)]
    ctas = [c for c in cfg["ctas"] if not validate_cta(c, rows)]
    videos = []
    for v in range(count):
        no = first + v
        folder = day / f"{no:02d}"
        if plan:
            pool = [by_key[k] for k in plan[v] if k in by_key] + [f for f in pool if fact_key(f) not in planned]
        pairs, spare = [], []
        while len(pairs) < per and pool:
            cand = pool.pop(0)
            names = {N.slug(x) for q in pairs for x in (q["a"], q["b"])}
            if {N.slug(cand["a"]), N.slug(cand["b"])} & names:
                spare.append(cand); continue                      # no topic twice in one video
            if cooldown.clash(fact_key(cand), [p["key"] for p in pairs], part):
                spare.append(cand); continue                      # never the same combination twice
            log(f"video {no:02d}: {cand['a']} / {cand['b']}")
            prep = prepare_pair(cand, folder / "img", taken, log)
            if prep:
                pairs.append(dict(prep, belief=cand["belief"], truth=cand["truth"], proof=cand["proof"], sources=list(cand["sources"]),
                                  note=cand.get("note", "")))
                taken |= set(prep["photo_ids"])
        pool = spare + pool
        if len(pairs) < 2:
            why = ("fact bank exhausted: add checked rows to config/niche_b_facts.json (or `niche b --reset`)" if not pool
                   else "not enough facts with good photos")
            videos.append({"no": no, "folder": str(folder), "status": "FAILED", "why": why})
            continue
        hook = hook if hook is not None else _pick(hooks, used["hooks"], lambda x: x, rng)
        cta = _pick(ctas, used["ctas"], lambda c: c["title"], rng)
        try:
            from review import watcher
            watcher.unload()                                      # free the GPU before voice + render
        except Exception:
            pass
        mg = MUSIC_GAIN if music_gain is None else music_gain
        r = D.build_v2(f"niche_b_{date}_{no:02d}", pairs, hook, brand=cfg["brand"], music_gain=mg, max_sec=cfg["max_sec"],
                       out_dir=folder, cta=cta, timeline=timeline, wall=cfg.get("wall", "MONEY MYTHS"), speeds=SPEEDS, badge=None,
                       host="marie")                              # Marie is the MAIN host of every Niche B Short
        built = pairs[:r["pairs_used"]]
        fails = [i for i in r["qc"] if i.get("severity") == "fail"]
        status = "OK" if not fails and r["seconds"] <= 58 else "FAILED QC"
        spoken_hook = fill_hook(hook, len(built))
        notes = [f"{p['a']} / {p['b']}: {p['note']}" for p in built if p["note"]]
        meta = {"no": no, "date": date, "status": status, "seconds": r["seconds"], "hook": spoken_hook, "cta": r.get("cta") or {"title": cta["title"]},
                "title": make_title(len(built)), "description": _description(spoken_hook, built), "disclaimer": DISCLAIMER, "qc": r["qc"], "notes": notes,
                "host": "marie",
                "pairs": [{k: p[k] for k in ("a", "b", "key", "belief", "truth", "proof", "sources", "credits", "flags")} for p in built],
                "unused_pairs": [p["key"] for p in pairs[r["pairs_used"]:]],
                "marie": r.get("marie") or []}
        (folder / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
        N._tidy(folder); N._contact(folder); N._photo_sheet(folder, built)
        meta["file"] = N.save_as_title(folder, meta["title"])
        N.save_4k(folder, meta)
        (folder / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
        if status == "OK":
            used["pairs"] += [p["key"] for p in built if p["key"] not in used["pairs"]]
            used["photos"] += [i for p in built for i in p["photo_ids"]]
            used["hooks"].append(hook)
            used["ctas"].append(cta["title"])
            used["videos"].append({"date": date, "no": no, "pairs": [p["key"] for p in built]})
            save_used(used)
        videos.append({"no": no, "folder": str(folder), "status": status, "seconds": r["seconds"], "title": meta["title"],
                       "file": meta.get("file", "short.mp4"), "hook": spoken_hook,
                       "cta": meta["cta"], "pairs": [f"{p['a']} / {p['b']}" for p in built], "notes": notes,
                       "flags": [f for p in built for f in p["flags"]], "qc_fails": [i["detail"] for i in fails]})
    summary = day / "summary.md"
    summary.write_text(_summary(date, _all_videos(day, videos)), encoding="utf-8")
    return {"date": date, "videos": videos, "summary": str(summary)}


def _all_videos(day: Path, this_run: list[dict]) -> list[dict]:
    """This run's videos plus the earlier ones of the same day (read from their meta.json), so summary.md always covers the whole day."""
    have = {v["no"] for v in this_run}
    out = list(this_run)
    for d in sorted(day.iterdir()):
        m = d / "meta.json"
        if d.is_dir() and d.name.isdigit() and int(d.name) not in have and m.exists():
            x = json.loads(m.read_text(encoding="utf-8"))
            out.append({"no": x["no"], "folder": str(d), "status": x["status"], "seconds": x["seconds"], "title": x["title"],
                        "file": x.get("file", "short.mp4"), "hook": x.get("hook", ""),
                        "cta": x.get("cta") or {}, "pairs": [f"{q['a']} / {q['b']}" for q in x["pairs"]], "notes": x.get("notes", []),
                        "flags": [f for q in x["pairs"] for f in q["flags"]], "qc_fails": [i["detail"] for i in x["qc"] if i.get("severity") == "fail"]})
    return sorted(out, key=lambda v: v["no"])


def _summary(date: str, videos: list[dict]) -> str:
    out = [f"# Niche B money-myth review - {date}", "",
           "Review only: nothing is queued or published. Education only, not financial advice. Read the facts and sources, watch each video, then say which to approve.", ""]
    for v in videos:
        out.append(f"## Video {v['no']:02d} - {v['status']}")
        if v["status"] == "FAILED":
            out += [f"- {v['why']}", ""]
            continue
        out += [f"- file: {v['folder']}/{v.get('file', 'short.mp4')} ({v['seconds']} s)", f"- title: {v['title']}",
                f"- host: Dr. Marie Curie-ous", f"- myths: {'; '.join(v['pairs'])}"]
        if v.get("hook"):
            out.append(f"- hook: {v['hook']}")
        if v.get("cta"):
            out.append(f"- end call ({v['cta'].get('title', '')}): " + " / ".join(v["cta"].get("lines", [])))
        out += [f"- NOTE: {n}" for n in v.get("notes", [])] + [f"- CHECK: {f}" for f in v["flags"]] + [f"- QC FAIL: {d}" for d in v["qc_fails"]] + [""]
    return "\n".join(out)
