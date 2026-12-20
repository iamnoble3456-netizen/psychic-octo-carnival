"""NICHE A: "What's the difference?" Shorts hosted by the Einstein-style classroom teacher.
The human says "I need N niche a"; the agent runs `python cli.py niche a --count N`. make(count) builds N review videos into
work/niche_a/<date>/NN/ (short.mp4, script.json, credits.txt, meta.json, contact.jpg, photos.jpg) plus work/niche_a/<date>/summary.md.
It NEVER queues, schedules or publishes: the human watches first. Pairs come from config/niche_a_pairs.json (curated), topped up by
Gemini TEXT when the bank runs low (flagged: AI-written facts need a human check). Photos are licensed Pexels photos, screened by the
local vision model; every credit line is written."""
from __future__ import annotations

import base64
import datetime
import io
import json
import random
import re
import shutil
import subprocess
import time
from pathlib import Path

import requests
from PIL import Image

from config import settings as S
from production import cooldown, niches

BANK = S.ROOT / "config" / "niche_a_pairs.json"
BASE = S.WORK / "niche_a"
USED = BASE / "used.json"
UA = {"User-Agent": "stop-scrolling-niche-a/1.0"}
FACT_MAX, JOKE_MAX, NAME_MAX = 64, 60, 16
MAX_PHOTO_CHECKS = 6
BANNED = re.compile(r"\b(kill|killed|dead|death|blood|gun|sex|sexy|nude|drug|drugs|suicide|hate|stupid|idiot|dumb|damn|hell|crap)\b", re.I)
BAD_ALT = re.compile(r"\b(illustration|drawing|painting|toy|statue|sculpture|cartoon|plush|stuffed|person|people|man|woman|boy|girl|child|"
                     r"children|kid|kids|hand|hands|holding|tattoo|logo|sign|map|skeleton|skull|dish|food|meat|recipe|cooked|restaurant|"
                     r"leather|shoe|shoes|cage|collage)\b", re.I)


# ---- pairs ---------------------------------------------------------------------------------------------------------------------
def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def pair_key(p: dict) -> str:
    return "|".join(sorted((slug(p["a"]), slug(p["b"]))))


def validate_pair(p: dict) -> list[str]:
    """Problems that would make the video wrong or ugly (empty list = fine). Captions must fit in two clean lines; texts stay short and clean."""
    from production import diffshort as D
    bad = [f"missing {k}" for k in ("a", "b", "fact_a", "fact_b", "joke") if not isinstance(p.get(k), str) or not p[k].strip()]
    if bad:
        return bad
    if slug(p["a"]) == slug(p["b"]):
        bad.append("a and b are the same animal")
    for k in ("a", "b"):
        if len(p[k].strip()) > NAME_MAX:
            bad.append(f"{k} name longer than {NAME_MAX} characters")
    for k, mx in (("fact_a", FACT_MAX), ("fact_b", FACT_MAX), ("joke", JOKE_MAX)):
        t = p[k].strip()
        if len(t) > mx:
            bad.append(f"{k} too long ({len(t)} > {mx})")
        if not t.endswith((".", "!", "?")):
            bad.append(f"{k} must end with punctuation")
        if D.layout(t) is None:
            bad.append(f"{k} does not fit two caption lines")
    if not p["fact_b"].startswith("While "):
        bad.append("fact_b must start with 'While ' (the contrast beat)")
    if p["fact_a"].strip() == p["fact_b"].strip():
        bad.append("both facts are identical")
    if BANNED.search(" ".join(str(p[k]) for k in ("a", "b", "fact_a", "fact_b", "joke"))):
        bad.append("unsafe or off-brand word")
    return bad


def bank() -> list[dict]:
    return json.loads(BANK.read_text(encoding="utf-8"))


def load_used() -> dict:
    try:
        u = json.loads(USED.read_text(encoding="utf-8"))
    except Exception:
        u = {}
    return {"pairs": u.get("pairs", []), "photos": u.get("photos", []), "hooks": u.get("hooks", []), "ctas": u.get("ctas", []),
            "videos": u.get("videos", [])}


def save_used(u: dict) -> None:
    BASE.mkdir(parents=True, exist_ok=True)
    USED.write_text(json.dumps(u, indent=1), encoding="utf-8")


def pick_pairs(pool: list[dict], used: dict, n: int, rng: random.Random) -> list[dict]:
    """n valid, unused pairs in random order; no animal appears twice in one pick."""
    seen_names, out = set(), []
    gone = cooldown.blocked(used, datetime.date.today().isoformat())
    cand = [p for p in pool if pair_key(p) not in gone and not validate_pair(p)]
    rng.shuffle(cand)
    for p in cand:
        names = {slug(p["a"]), slug(p["b"])}
        if names & seen_names:
            continue
        out.append(p); seen_names |= names
        if len(out) == n:
            break
    return out


def pick_hook(hooks: list[str], used: dict, rng: random.Random) -> str:
    recent = set(used["hooks"][-max(len(hooks) // 2, 1):])
    fresh = [h for h in hooks if h not in recent] or hooks
    return rng.choice(fresh)


CTA_TITLE_MAX, CTA_LINE_MAX, CTA_WORDS_MAX = 16, 44, 8
CTA_TOKENS = re.compile(r"\{(?!(?:a|b|n)\})[^}]*\}")
# 2026-12-09 (the human): "stop begging": the sign-off is ONE short line (a question, a challenge, a share) and never asks for the subscribe.
BEGGING = re.compile(r"(?i)\b(subscrib\w*|please|don'?t forget|smash|hit the|like and|follow|detention|or i\b|call your parents|repeat the year)")


def validate_cta(c: dict, pairs: list[dict] | None = None) -> list[str]:
    """Problems with one sign-off (empty list = fine): short chalk title and exactly ONE spoken line, at most CTA_WORDS_MAX words, that fits two
    caption lines (checked with the names of every pair in `pairs`, default the bank), a known icon, and no begging (no subscribe ask)."""
    from production import diffshort as D
    if not isinstance(c, dict) or not isinstance(c.get("title"), str) or not c["title"].strip():
        return ["missing title"]
    bad = []
    if len(c["title"]) > CTA_TITLE_MAX:
        bad.append(f"title longer than {CTA_TITLE_MAX} characters")
    lines = c.get("lines")
    if not isinstance(lines, list) or len(lines) != 1:
        return bad + ["needs exactly 1 line (the whole sign-off must stay under 5 s)"]
    if any(not (isinstance(x, (list, tuple)) and len(x) == 2 and all(isinstance(y, str) and y.strip() for y in x)) for x in lines):
        return bad + ["every line must be [text, icon]"]
    for text, icon in lines:
        if icon not in D.CTA_ICONS:
            bad.append(f"unknown icon '{icon}'")
        if icon == "subscribe" or BEGGING.search(text):
            bad.append(f"begging (no subscribe ask, no 'please', no threats): {text}")
        if len(text) > CTA_LINE_MAX or len(text.split()) > CTA_WORDS_MAX:
            bad.append(f"line too long (max {CTA_WORDS_MAX} words, {CTA_LINE_MAX} characters): {text}")
        if not text.endswith((".", "!", "?")):
            bad.append(f"line must end with punctuation: {text}")
        if CTA_TOKENS.search(text):
            bad.append(f"unknown {{token}} in: {text}")
        if BANNED.search(text):
            bad.append(f"unsafe or off-brand word in: {text}")
    for p in pairs if pairs is not None else bank():                      # the names it will speak must still fit two caption lines
        for text, _ in D.fill_cta(c, p, 3):
            if D.layout(text) is None:
                bad.append(f"does not fit two caption lines with {p['a']}/{p['b']}: {text}")
                break
    return bad


def pick_cta(ctas: list[dict], used: dict, rng: random.Random) -> dict:
    """This video's own sign-off: not one of the recent ones (same rotation as the hooks)."""
    ok = [c for c in ctas if not validate_cta(c)] or ctas
    recent = set(used.get("ctas", [])[-max(len(ok) // 2, 1):])
    fresh = [c for c in ok if c["title"] not in recent] or ok
    return rng.choice(fresh)


def make_title(pairs: list[dict]) -> str:
    parts = [f"{p['a']} vs {p['b']}" for p in pairs]
    while parts:
        t = f"What's the difference? {', '.join(parts)} | STOP SCROLLING"
        if len(t) <= 100:
            return t
        parts.pop()
    return "What's the difference? | STOP SCROLLING"


def generate_pairs(n: int, avoid: set[str], log=print) -> list[dict]:
    """Ask Gemini (text only) for more look-alike pairs. Result is validated, de-duplicated and marked source=gemini, facts_checked=False."""
    key = S.key("gemini")
    if not key or n <= 0:
        return []
    from google import genai
    prompt = (f"Write {n + 4} NEW pairs of real animals that people commonly confuse, for a funny, kid-safe classroom comedy Short. Reply ONLY a JSON list "
              "of objects with keys a, b, fact_a, fact_b, joke, qa, qb, sa, sb. a and b are common names (max 14 characters each). fact_a: one TRUE trait of a "
              "that is visible in a photo, max 50 characters, e.g. 'Frogs have smooth, wet skin.' fact_b: starts with 'While ' and gives the contrasting "
              "trait of b, max 50 characters. joke: one clean dry punchline, max 45 characters, never about people's looks. qa, qb: photo search "
              f"words for each animal. sa, sb: 'head' if the trait shows in a head shot (snout, ears, beard) else 'body'. Do NOT use any of these pairs: {sorted(avoid)}.")
    client = genai.Client(api_key=key)
    resp = None
    for attempt in range(4):
        try:
            resp = client.models.generate_content(model=S.GEMINI_MODEL, contents=prompt,
                                                  config={"response_mime_type": "application/json", "temperature": 0.7})
            break
        except Exception as e:
            if attempt == 3 or not any(c in str(e) for c in ("503", "429", "UNAVAILABLE")):
                log(f"gemini pair generation failed: {str(e)[:90]}")
                return []
            time.sleep(10 * (attempt + 1))
    try:
        raw = json.loads(resp.text)
    except Exception:
        return []
    out, keys = [], set(avoid)
    for p in raw if isinstance(raw, list) else []:
        if not isinstance(p, dict) or validate_pair(p) or pair_key(p) in keys:
            continue
        keys.add(pair_key(p))
        out.append({**{k: p[k] for k in ("a", "b", "fact_a", "fact_b", "joke")}, "qa": p.get("qa") or p["a"], "qb": p.get("qb") or p["b"],
                    "sa": "head" if p.get("sa") == "head" else "body", "sb": "head" if p.get("sb") == "head" else "body",
                    "source": "gemini", "facts_checked": False})
    return out[:n]


# ---- photos --------------------------------------------------------------------------------------------------------------------
def search_photos(query: str, n: int = 20) -> list[dict]:
    k = S.key("pexels")
    if not k:
        return []
    r = None
    for attempt in range(3):                                   # a timeout must not drop a whole pair (it did once: 'ant macro')
        try:
            r = requests.get("https://api.pexels.com/v1/search", headers={"Authorization": k, **UA}, timeout=30,
                             params={"query": query, "per_page": n, "orientation": "landscape"})
            r.raise_for_status()
            break
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))
    return [dict(id=str(x["id"]), alt=x.get("alt") or "", photographer=x["photographer"], url=x["url"], src=x["src"]["large"], w=x["width"])
            for x in r.json().get("photos", [])]


def rank_candidates(cands: list[dict], name: str, other: str, taken: set[str]) -> list[dict]:
    """Drop photos already used, ones whose caption mentions people/toys/drawings or the OTHER animal; photos whose caption names this animal first."""
    def has(alt, w):
        return re.search(rf"\b{re.escape(w.lower())}s?\b", alt.lower()) is not None
    scored = []
    for i, c in enumerate(cands):
        if c["id"] in taken or BAD_ALT.search(c["alt"]) or (c["alt"] and has(c["alt"], other)) or c.get("w", 9999) < 800:
            continue
        scored.append((0 if has(c["alt"], name) else 1 if not c["alt"] else 2, i, c))
    return [c for _, _, c in sorted(scored, key=lambda t: t[:2])]


def vision_check(path: Path, subject: str, other: str, trait_subject: str, trait_other: str) -> dict:
    """Local vision model: is it really a living <subject>, no text/watermark/person, big enough in the frame, and does it show the trait?
    ok=False rejects the photo. verified=True only when the model picked the subject's trait; trait_visible = it says the trait can be seen;
    size = large | medium. When the model is unavailable the photo is accepted but flagged (verified False) for a human eyeball."""
    from review import watcher
    try:
        im = Image.open(path).convert("RGB")
        im.thumbnail((640, 640))
        buf = io.BytesIO(); im.save(buf, "JPEG", quality=85)
        ans = watcher.ask([base64.b64encode(buf.getvalue()).decode()],
                          f"This photo should show a {subject} (not a {other}). Reply ONLY JSON: "
                          '{"is_subject": true/false, "subject_size": "large"|"medium"|"small", "subject_count": "one"|"two"|"many", '
                          '"framing": "whole_body"|"head_closeup"|"partial", "view": "clear"|"cluttered"|"dark", "text_or_watermark": true/false, '
                          '"person_visible": true/false, "trait_visible": true/false, '
                          '"closer_match": "1"|"2"|"unclear"}. '
                          f"is_subject = the main subject is a real, living {subject} (not a drawing, toy or a {other}). person_visible = any person or hand. "
                          "subject_size = how much of the picture the animal fills: large = most of it, medium = about a third, small = a tiny part of it. "
                          f"subject_count = how many {subject}s are clearly visible (many = more than three). "
                          "framing = whole_body if the animal's whole body is visible from head to tail or feet, head_closeup if the picture is mostly its head or face, "
                          "partial if part of its body is cut off by the frame. "
                          "view = clear if the animal is well lit and nothing (a fence, saddle, rope, other animals or objects) covers or crowds it; "
                          "cluttered if something covers or crowds it; dark if it is too dark to see its details. "
                          f"trait_visible = this detail can be clearly seen in the photo: \"{trait_subject}\". "
                          f"closer_match: which description fits the animal better, 1 = \"{trait_subject}\" or 2 = \"{trait_other}\"; "
                          "\"unclear\" if that detail cannot be seen.", keep="20m")
    except Exception as e:
        return {"checked": False, "ok": True, "verified": False, "trait_visible": False, "size": None, "count": None, "view": None, "framing": None, "why": f"vision check unavailable: {str(e)[:60]}"}
    match = str(ans.get("closer_match", "unclear")).strip().lower()
    size = str(ans.get("subject_size", "")).strip().lower()
    count = str(ans.get("subject_count", "")).strip().lower()
    base = {"checked": True, "verified": False, "trait_visible": False, "size": size or None, "count": count or None,
            "view": str(ans.get("view", "")).strip().lower() or None, "framing": str(ans.get("framing", "")).strip().lower() or None}
    if ans.get("is_subject") is not True:
        return {**base, "ok": False, "why": f"not a {subject}"}
    if size == "small":
        return {**base, "ok": False, "why": "animal too small in the frame"}
    if ans.get("text_or_watermark") is True or ans.get("person_visible") is True:
        return {**base, "ok": False, "why": "text, watermark or a person in the photo"}
    if match == "2":
        return {**base, "ok": False, "why": f"shows the {other}'s trait"}
    return {**base, "ok": True, "verified": match == "1", "trait_visible": ans.get("trait_visible") is True,
            "why": "model saw the trait" if match == "1" else "trait not visible"}


def is_grayscale(path: Path) -> bool:
    """True for black-and-white photos (they look wrong next to a colour card)."""
    import numpy as np
    hsv = np.asarray(Image.open(path).convert("RGB").resize((96, 96)).convert("HSV"))
    return float(hsv[..., 1].mean()) < 18.0


def is_dull(path: Path) -> bool:
    """True for a very dark photo, or a dark and washed-out one (toned monochrome, murky): the colour check above misses those (a dog portrait in
    sepia-black passed it) and they look dead next to a bright card. Pale subjects on snow are bright, so they stay out."""
    import numpy as np
    hsv = np.asarray(Image.open(path).convert("RGB").resize((96, 96)).convert("HSV")).astype("float32")
    sat, val = float(hsv[..., 1].mean()), float(hsv[..., 2].mean())
    return val < 70.0 or (sat < 38.0 and val < 110.0)


def photo_score(v: dict, gray: bool, want: str = "body") -> float:
    """Higher = better teaching picture. The big factor is FRAMING: a trait about the body (tail, humps, wings) needs the whole animal in view, a trait about
    the head (snout, ears, beard) needs a head shot. Then: the model saw the trait, one animal in a clear well-lit view, and colour."""
    fr = v.get("framing")
    framing = ({"whole_body": 4.0, "partial": 1.0, "head_closeup": 0.0} if want == "body" else {"head_closeup": 4.0, "whole_body": 2.0, "partial": 0.0}).get(fr, 0.0)
    s = framing + (2.0 if v.get("verified") else 0.0) + (1.0 if v.get("trait_visible") else 0.0)
    s -= {"many": 3.0, "three": 1.0, "two": 0.5}.get(v.get("count"), 0.0)       # one clear animal teaches best; a crowd or colony does not
    s -= {"cluttered": 2.0, "dark": 4.0}.get(v.get("view"), 0.0)                 # fences, saddles, shadows hide the trait
    return s - (3.0 if gray else 0.0)


def _download(url: str, dest: Path) -> bool:
    try:
        r = requests.get(url, headers=UA, timeout=60)
        r.raise_for_status()
        im = Image.open(io.BytesIO(r.content)).convert("RGB")
    except Exception:
        return False
    if im.width < 700:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "JPEG", quality=92)
    return True


def fetch_photo(animal: str, query: str, other: str, trait: str, trait_other: str, dest: Path, taken: set[str], log=print, want: str = "body", bright: bool = False) -> dict | None:
    """Best usable photo among up to MAX_PHOTO_CHECKS candidates (a perfect one ends the search early): {file, id, credit, verified, why, score}; None if none.
    bright=True (Niche A1 only) also scores down dark / washed-out photos (is_dull); Niche A keeps its own scoring exactly as it was."""
    try:
        cands = rank_candidates(search_photos(query), animal, other, taken)
    except Exception as e:
        log(f"  pexels search failed for '{query}': {str(e)[:70]}")
        return None
    best, tried = None, 0
    for c in cands:
        if tried >= MAX_PHOTO_CHECKS:
            break
        tmp = dest.with_name(f"{dest.stem}.cand{tried}.jpg")
        if not _download(c["src"], tmp):
            continue
        tried += 1
        v = vision_check(tmp, animal.lower(), other.lower(), trait, trait_other)
        if not v["ok"]:
            log(f"  skipped a {animal} photo: {v['why']}")
            tmp.unlink(missing_ok=True)
            continue
        gray = is_grayscale(tmp)
        dull = bright and not gray and is_dull(tmp)
        sc = photo_score(v, gray or dull, want)                    # black and white, or dark and washed out: scored down and flagged for an eyeball
        why = v["why"] + ("; black and white" if gray else "; dark or washed out" if dull else "")
        gray = gray or dull
        if best is None or sc > best["score"]:
            if best:
                Path(best["file"]).unlink(missing_ok=True)
            best = {"file": str(tmp), "id": c["id"], "verified": v["verified"], "why": why, "score": sc, "gray": gray,
                    "credit": f"Photo by {c['photographer']} on Pexels ({c['url']})"}
        else:
            tmp.unlink(missing_ok=True)
        if best["score"] >= 7:
            break
    if not best:
        return None
    Path(best["file"]).replace(dest)
    best["file"] = str(dest)
    return best


def _trait(fact: str) -> str:
    return re.sub(r"^While ", "", fact.strip())


def prepare_pair(p: dict, img_dir: Path, taken: set[str], log=print) -> dict | None:
    """Pair dict for diffshort.build_v2 (with photos + credits), or None when no good photo exists for one of the animals."""
    a, b = p["a"], p["b"]
    pa = fetch_photo(a, p.get("qa") or a, b, _trait(p["fact_a"]), _trait(p["fact_b"]), img_dir / f"{slug(a)}.jpg", taken, log, p.get("sa", "body"), bool(p.get("bright")))
    if not pa:
        log(f"  no usable photo for {a}")
        return None
    pb = fetch_photo(b, p.get("qb") or b, a, _trait(p["fact_b"]), _trait(p["fact_a"]), img_dir / f"{slug(b)}.jpg", taken | {pa["id"]}, log, p.get("sb", "body"), bool(p.get("bright")))
    if not pb:
        log(f"  no usable photo for {b}")
        return None
    flags = [f"{n}: photo not machine-verified ({x['why']}), eyeball it" for n, x in ((a, pa), (b, pb)) if not x["verified"] or x["gray"]]
    if p.get("source") == "gemini" and not p.get("facts_checked"):
        flags.append("AI-written facts: check them before posting")
    return dict(a=a, b=b, a_img=pa["file"], b_img=pb["file"], fact_a=p["fact_a"], fact_b=p["fact_b"], joke=p["joke"],
                credits=[pa["credit"], pb["credit"]], flags=flags, photo_ids=[pa["id"], pb["id"]], key=pair_key(p))


# ---- build ---------------------------------------------------------------------------------------------------------------------
def _tidy(folder: Path) -> None:
    """Keep only what the human needs; the frame JPEGs alone are hundreds of MB."""
    shutil.rmtree(folder / "frames", ignore_errors=True)
    for pat in ("v*.wav", "voice.wav", "bed.wav", "raw.mp4", "silent.mp4"):
        for f in folder.glob(pat):
            f.unlink(missing_ok=True)


def save_4k(folder: Path, meta: dict) -> None:
    """Every niche Short also gets its 4K upload copy `<title> 4K.mp4` (production/uhd.py; the human, 2026-12-19: 4K only, all
    niches). meta['file_4k'] names it; upload that file, review and QC stay on the 1080p one."""
    from production import uhd
    src = folder / meta.get("file", "short.mp4")
    if src.exists():
        meta["file_4k"] = uhd.upload_copy(src).name


def save_as_title(folder: Path, title: str) -> str:
    """Rename short.mp4 to a filesystem-safe copy of the video's title. Returns the file name (meta['file']).
    Idempotent: if short.mp4 is already gone and the titled file exists, returns that name (never clobbers meta with 'short.mp4')."""
    name = re.sub(r'[<>:"/\\|?*\n\r\t]', "", title)
    name = re.sub(r"\s+", " ", name).strip(" .")
    if len(name) > 90:
        name = name[:90].rstrip(" .")
    name = name or "short"
    dst = folder / f"{name}.mp4"
    src = folder / "short.mp4"
    if src.exists():
        if dst.resolve() != src.resolve():
            if dst.exists():
                dst.unlink()
            src.rename(dst)
        return dst.name
    if dst.exists():
        return dst.name
    # already renamed under a different sanitisation, or the video is gone: keep an existing mp4 name if any
    vids = [p for p in folder.glob("*.mp4") if p.name not in ("raw.mp4", "silent.mp4")]
    return vids[0].name if vids else "short.mp4"


def _contact(folder: Path) -> None:
    src = folder / "short.mp4"
    if not src.exists():
        vids = [p for p in folder.glob("*.mp4") if p.name not in ("raw.mp4", "silent.mp4")]
        if not vids:
            return
        src = vids[0]
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf", "fps=1/3,scale=180:-1,tile=9x2",
                    "-frames:v", "1", str(folder / "contact.jpg")], capture_output=True)


def _photo_sheet(folder: Path, pairs: list[dict]) -> None:
    """photos.jpg: every photo of the video with its label, one pair per row, so a human can confirm each animal in one glance."""
    from PIL import ImageDraw, ImageFont
    w, h, bar = 420, 300, 34
    sheet = Image.new("RGB", (w * 2 + 10, (h + bar) * len(pairs)), "white")
    d = ImageDraw.Draw(sheet)
    font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 22)
    for r, p in enumerate(pairs):
        for c, (name, f) in enumerate(((p["a"], p["a_img"]), (p["b"], p["b_img"]))):
            try:
                im = Image.open(f).convert("RGB")
            except Exception:
                continue
            im.thumbnail((w, h))
            x, y = c * (w + 10), r * (h + bar)
            sheet.paste(im, (x, y + bar))
            d.text((x + 6, y + 4), name.upper(), fill=(20, 20, 20), font=font)
    sheet.save(folder / "photos.jpg", quality=88)


def _description(hook: str, pairs: list[dict]) -> str:
    lines = [hook, ""] + [f"{p['a']} vs {p['b']}: {p['fact_a']} {p['fact_b']}" for p in pairs]
    lines += ["", "Photo credits:"] + [c for p in pairs for c in p["credits"]] + ["", "#shorts #animals #whatsthedifference"]
    return "\n".join(lines)


def _pool(used: dict, need: int, rng: random.Random, log) -> list[dict]:
    gone = cooldown.blocked(used, datetime.date.today().isoformat())   # back after the cooldown, see production/cooldown.py
    pool = [p for p in bank() if pair_key(p) not in gone and not validate_pair(p)]
    if len(pool) < need:
        extra = generate_pairs(need - len(pool) + 4, {pair_key(p) for p in bank()} | set(used["pairs"]), log)
        if extra:
            log(f"bank is running low: added {len(extra)} Gemini-written pairs (facts flagged for a human check)")
        pool += extra
    rng.shuffle(pool)
    return pool


def plan_from(day: Path) -> list[list[str]]:
    """Pair keys of every video of an earlier run (read from its NN/meta.json), in video order: lets a rebuild reuse the same pairs."""
    out = []
    for d in sorted(Path(day).iterdir()):
        m = d / "meta.json"
        if d.is_dir() and d.name.isdigit() and m.exists():
            out.append([pair_key(q) for q in json.loads(m.read_text(encoding="utf-8"))["pairs"]])
    return out


def make(count: int = 1, per_video: int | None = None, seed: int | None = None, log=print, plan: list[list[str]] | None = None,
         music_gain: float | None = None, hook: str | None = None) -> dict:
    """Build `count` Niche A review videos. Returns {'date', 'videos': [...], 'summary': path}. Nothing is queued or published.
    plan = explicit pair keys per video (see plan_from): those pairs are used as given, ignoring the used list.
    music_gain overrides the bed level (0 = no BGM); hook overrides the spoken hook for every video in the run."""
    from production import diffshort as D
    cfg = niches.load("a")
    per = per_video or cfg["pairs_per_video"]
    rng = random.Random(seed)
    used = load_used()
    date = datetime.date.today().isoformat()
    day = BASE / date
    day.mkdir(parents=True, exist_ok=True)
    first = 1 + sum(1 for d in day.iterdir() if d.is_dir() and d.name.isdigit())
    if plan:
        count = len(plan)
    by_key = {pair_key(q): q for q in bank()}
    pool = _pool(used, count * per + 4, rng, log)
    taken = set(used["photos"])
    part = cooldown.partners(used)
    batch_keys: set[str] = set()
    planned = {k for v in plan for k in v} if plan else set()
    videos = []
    for v in range(count):
        no = first + v
        folder = day / f"{no:02d}"
        pairs, spare = [], []
        if plan:                                                  # the planned pairs first; replacements never come from another video's plan
            pool = [by_key[k] for k in plan[v] if k in by_key] + [q for q in pool if pair_key(q) not in planned]
        while len(pairs) < per and pool:
            cand = pool.pop(0)
            if pair_key(cand) in batch_keys:
                continue
            if cooldown.clash(pair_key(cand), [p["key"] for p in pairs], part):
                spare.append(cand); continue                      # never the same combination twice
            names = {slug(x) for q in pairs for x in (q["a"], q["b"])}
            if {slug(cand["a"]), slug(cand["b"])} & names:
                spare.append(cand); continue                      # no animal twice in one video
            log(f"video {no:02d}: {cand['a']} vs {cand['b']}")
            prep = prepare_pair(cand, folder / "img", taken, log)
            if prep:
                pairs.append(prep); taken |= set(prep["photo_ids"]); batch_keys.add(prep["key"])
        pool = spare + pool
        if len(pairs) < 2:
            videos.append({"no": no, "folder": str(folder), "status": "FAILED", "why": "not enough pairs with good photos"})
            continue
        hook = hook if hook is not None else pick_hook(cfg["hooks"], used, rng)
        cta = pick_cta(cfg["ctas"], used, rng)
        try:
            from review import watcher
            watcher.unload()                                      # free the GPU before voice + render
        except Exception:
            pass
        mg = 0.3 if music_gain is None else music_gain
        r = D.build_v2(f"niche_a_{date}_{no:02d}", pairs, hook, brand=cfg["brand"], music_gain=mg, max_sec=cfg["max_sec"], out_dir=folder, cta=cta,
                       marie="tag")                                # solo comparison; Marie may tag the very end
        built = pairs[:r["pairs_used"]]
        fails = [i for i in r["qc"] if i.get("severity") == "fail"]
        status = "OK" if not fails and r["seconds"] <= 58 else "FAILED QC"
        meta = {"no": no, "date": date, "status": status, "seconds": r["seconds"], "hook": hook, "cta": r.get("cta") or {"title": cta["title"]},
                "title": make_title(built),
                "description": _description(hook, built), "qc": r["qc"],
                "pairs": [{k: p[k] for k in ("a", "b", "fact_a", "fact_b", "joke", "credits", "flags")} for p in built],
                "unused_pairs": [p["key"] for p in pairs[r["pairs_used"]:]],
                "marie": r.get("marie") or []}
        (folder / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
        _tidy(folder); _contact(folder); _photo_sheet(folder, built)
        meta["file"] = save_as_title(folder, meta["title"])
        save_4k(folder, meta)
        (folder / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
        if status == "OK":
            used["pairs"] += [p["key"] for p in built if p["key"] not in used["pairs"]]
            used["photos"] += [i for p in built for i in p["photo_ids"]]
            used["hooks"].append(hook)
            used["ctas"].append(cta["title"])
            used["videos"].append({"date": date, "no": no, "pairs": [p["key"] for p in built]})
            save_used(used)
        videos.append({"no": no, "folder": str(folder), "status": status, "seconds": r["seconds"], "title": meta["title"],
                       "file": meta.get("file", "short.mp4"), "hook": hook, "cta": meta["cta"],
                       "pairs":[f"{p['a']} vs {p['b']}" for p in built], "flags": [f for p in built for f in p["flags"]],
                       "qc_fails": [i["detail"] for i in fails]})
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
                        "file": x.get("file", "short.mp4"),
                        "hook": x.get("hook", ""), "cta": x.get("cta") or {},
                        "pairs": [f"{q['a']} vs {q['b']}" for q in x["pairs"]], "flags": [f for q in x["pairs"] for f in q["flags"]],
                        "qc_fails": [i["detail"] for i in x["qc"] if i.get("severity") == "fail"]})
    return sorted(out, key=lambda v: v["no"])


def _summary(date: str, videos: list[dict]) -> str:
    out = [f"# Niche A review - {date}", "", "Review only: nothing is queued or published. Watch each video, then say which to approve.", ""]
    for v in videos:
        out.append(f"## Video {v['no']:02d} - {v['status']}")
        if v["status"] == "FAILED":
            out += [f"- {v['why']}", ""]
            continue
        out += [f"- file: {v['folder']}/{v.get('file', 'short.mp4')} ({v['seconds']} s)", f"- title: {v['title']}", f"- pairs: {'; '.join(v['pairs'])}"]
        if v.get("hook"):
            out.append(f"- hook: {v['hook']}")
        if v.get("cta"):
            out.append(f"- end call ({v['cta'].get('title', '')}): " + " / ".join(v["cta"].get("lines", [])))
        out += [f"- CHECK: {f}" for f in v["flags"]] + [f"- QC FAIL: {d}" for d in v["qc_fails"]] + [""]
    return "\n".join(out)


def reset() -> None:
    """Forget which pairs/photos/hooks were used (the pair bank is reusable)."""
    USED.unlink(missing_ok=True)
