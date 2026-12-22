"""NICHE A2: "What's the difference?" for psychology words - the classroom teacher, fast and sourced.
The human says "I need N niche a2"; the agent runs `python cli.py niche a2 --count N`. Per pair (the format that got 2.6M views elsewhere,
done accurately): "This is a psychopath, like <character>." (card A) -> "This is a sociopath, like <character>." (card B) -> "So what's the
difference?" (the signature line, every pair) -> the definition of each (the card being explained grows). The LAST pair of every video is a
`debate` row (an arguable character pick) and the sign-off asks the viewer to argue it in the comments.
Rules that make it different from the copies:
- Pairs come ONLY from config/niche_a2_pairs.json: every row was checked against >= 2 sources on different sites (listed in meta.json and the
  description). Nothing is AI-written. When the bank runs out, `make` says so.
- Famous characters are NAMED, never shown: the card is a chalk drawing of the TRAIT (faceless figures, made locally by Z-Image Turbo through
  ComfyUI, production/a2_gen.py), else a licensed everyday photo, else a chalk icon card, always with a "think: <name>" chip
  (production/a2_art.py). Names must be in config/niche_a2_characters.json (fictional / public_domain / archetype); a real person may never be
  tied to a clinical word.
It NEVER queues, schedules or publishes: the human watches first."""
from __future__ import annotations

import base64
import datetime
import io
import json
import random
import re
from pathlib import Path
from urllib.parse import urlparse

from config import settings as S
from production import cooldown, niche_a as N, niches

BANK = S.ROOT / "config" / "niche_a2_pairs.json"
CHARS = S.ROOT / "config" / "niche_a2_characters.json"
BASE = S.WORK / "niche_a2"
USED = BASE / "used.json"
DEF_MAX, DIFF_MAX, LABEL_MAX_PX = 70, 140, 400           # a term label must fit above its card (diffshort draws it at 46 px, the card is 406 px)
CHAR_TYPES = {"fictional", "public_domain", "archetype"}
REAL_TYPES = {"public_domain"}                           # real people (historical): never next to a clinical word
CLUSTERS = {"dark traits", "social", "emotions", "influence", "relationships", "self"}
NUM = {1: ("One", "one"), 2: ("Two", "two"), 3: ("Three", "three"), 4: ("Four", "four"), 5: ("Five", "five")}
SPEEDS = {"hook": 1.12, "setup": 1.22, "fact": 1.18, "joke": 1.1, "outro": 1.15}   # brisk, like the 175-wpm references
REF_SPEEDS = {"setup": 1.3, "fact": 1.3}          # the reference Short talks faster (about 3 words a second): rapid, no time wasted
MUSIC_GAIN = 0.22
CATCH = "So what's the difference?"
HOOK_TOKENS = re.compile(r"\{(?!(?:n|N)\})[^}]*\}")
# words that state or imply a clinical label: never allowed in a row whose character is a real person
DIAG = re.compile(r"\b(psychopath\w*|sociopath\w*|narcissis\w*|disorder\w*|aspd|npd|bpd|diagnos\w*|clinical\w*|depress\w*|anxiety|"
                  r"bipolar|autis\w*|adhd|ocd|ptsd|schizo\w*|paranoi\w*|histrionic|antisocial|mental illness)\b", re.I)
BAD_ALT = re.compile(r"\b(illustration|drawing|cartoon|3d|render|logo|sign|signs|text|quote|letters?|words?|neon|poster|banner|"
                     r"screenshot|meme|collage|statue|mannequin)\b", re.I)
ART_DIR = BASE / "art"                                   # generated drawings, cached across runs (one set per pair and side)
ART_TRIES = 3                                            # drawings per card; the first the vision check passes is used
ART_MAX = 200
ART_BAD = re.compile(r"\b(text|words?|letters?|writing|written|sign|signs|logo|brand\w*|label\w*|poster|banner|caption|title|"
                     r"face|faces|portrait|photo\w*|realistic|statuette|trophy statue|oscar)\b", re.I)


# ---- the bank ------------------------------------------------------------------------------------------------------------------
def bank() -> list[dict]:
    return json.loads(BANK.read_text(encoding="utf-8"))


def characters() -> dict:
    """{lowercase canonical name: {"display": exact text for the chip and the voice, "type": fictional|public_domain|archetype}}"""
    return json.loads(CHARS.read_text(encoding="utf-8"))


def pair_key(p: dict) -> str:
    return "|".join(sorted((N.slug(p["x"]), N.slug(p["y"]))))


def registered_domain(url: str) -> str:
    """apa.org from dictionary.apa.org; nhs.uk from www.nhs.uk; ox.ac.uk from www.psy.ox.ac.uk (two labels, three after a short
    second-level label such as co/ac/gov/org/com/edu on a country code)."""
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    parts = host.split(".")
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in {"co", "ac", "gov", "org", "com", "edu", "net", "nhs"}:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def label(p: dict, side: str) -> str:
    """The word printed above a card: the term, or a shorter label_x / label_y when the term is too wide (the voice still says the term)."""
    return (p.get("label_" + side) or p[side]).strip()


def display(name: str, chars: dict | None = None) -> str:
    return (chars or characters())[name.lower()]["display"]


def intro(p: dict, side: str, chars: dict | None = None, like: bool = True) -> str:
    """The spoken line that shows a card: "This is a psychopath, like Hannibal Lecter." (kind trait: "This is confidence, like ...")."""
    term = p[side]
    who = display(p["char_" + side], chars)
    tail = f", like {who}." if like else "."                       # like=False: the reference format, just "This is a psychopath."
    if kind(p, side) == "trait":
        return f"This is {term.lower()}{tail}"
    from production import diffshort as D
    return f"This is {D.article(term)} {term.lower()}{tail}"


def kind(p: dict, side: str) -> str:
    """person = a noun for someone ("a psychopath"), trait = said bare ("confidence", "antisocial"); kind_x / kind_y override the row's kind."""
    return p.get("kind_" + side) or p.get("kind", "person")


def fits(text: str, pieces: int = 2) -> bool:
    """The line shows as clean captions: at most `pieces` caption screens of <= 2 balanced lines each."""
    from production import diffshort as D
    parts, _ = D.caption_plan(text, max(2.0, len(text) / 13), D.CAP_SIZES)
    return len(parts) <= pieces and all(D.layout(x) is not None for x in parts)


def validate_pair(p: dict, chars: dict | None = None) -> list[str]:
    """Problems that would make the video wrong, unfair or ugly (empty = fine)."""
    from production import a2_art, diffshort as D
    chars = chars if chars is not None else characters()
    need = ("x", "y", "char_x", "char_y", "def_x", "def_y", "diff", "scene_x", "scene_y", "art_x", "art_y", "icon_x", "icon_y", "cluster")
    bad = [f"missing {k}" for k in need if not isinstance(p.get(k), str) or not p[k].strip()]
    if bad:
        return bad
    if N.slug(p["x"]) == N.slug(p["y"]):
        bad.append("x and y are the same word")
    for k in ("x", "y"):
        if D._tw(label(p, k).upper(), 46) > LABEL_MAX_PX:
            bad.append(f"{k} label too wide for its card (set a shorter label_{k}): {label(p, k)}")
    if any(kind(p, s) not in ("person", "trait") for s in ("x", "y")):
        bad.append("kind must be person or trait")
    if p["cluster"] not in CLUSTERS:
        bad.append(f"unknown cluster '{p['cluster']}'")
    if not isinstance(p.get("debate"), bool):
        bad.append("debate must be true or false")
    real = bool(p.get("real_person"))
    for side in ("x", "y"):
        c = chars.get(p["char_" + side].lower())
        if not c:
            bad.append(f"char_{side} '{p['char_' + side]}' is not in config/niche_a2_characters.json")
            continue
        if c.get("type") not in CHAR_TYPES:
            bad.append(f"char_{side} has type '{c.get('type')}' (allowed: {sorted(CHAR_TYPES)})")
        real |= c.get("type") in REAL_TYPES
        if a2_art.chip_size(c["display"]) is None:
            bad.append(f"char_{side} name too long for the card chip: {c['display']}")
    if not bad and chars[p["char_x"].lower()]["display"] == chars[p["char_y"].lower()]["display"]:
        bad.append("both cards name the same character")
    names = {c["display"].lower() for c in chars.values()} | set(chars)
    for side in ("x", "y"):                                    # the drawing shows the trait, never the character
        a = p["art_" + side]
        if len(a) > ART_MAX:
            bad.append(f"art_{side} too long ({len(a)} > {ART_MAX})")
        if ART_BAD.search(a):
            bad.append(f"art_{side} asks for text, a face, a photo or a trademark: {ART_BAD.search(a).group(0)}")
        if "figure" not in a.lower():
            bad.append(f"art_{side} must draw faceless figures (say 'figure')")
        hit = [n for n in names if re.search(rf"\b{re.escape(n.removeprefix('the '))}\b", a, re.I)]
        if hit:
            bad.append(f"art_{side} names a character ({hit[0]}): describe the trait, never the character")
    if real and DIAG.search(" ".join(p[k] for k in ("x", "y", "def_x", "def_y", "diff")) + " " + p.get("note", "")):
        bad.append("a real person may never be tied to a clinical word (never diagnose real people)")
    for k in ("def_x", "def_y"):
        t = p[k].strip()
        if len(t) > DEF_MAX:
            bad.append(f"{k} too long ({len(t)} > {DEF_MAX})")
        if not t.endswith((".", "!", "?")):
            bad.append(f"{k} must end with punctuation")
        if not fits(t):
            bad.append(f"{k} does not fit the captions")
    if p["def_x"].strip() == p["def_y"].strip():
        bad.append("def_x and def_y are identical")
    if len(p["diff"]) > DIFF_MAX or not p["diff"].strip().endswith((".", "!", "?")):
        bad.append(f"diff must be <= {DIFF_MAX} characters and end with punctuation")
    if not bad:
        for side in ("x", "y"):
            if not fits(intro(p, side, chars)):
                bad.append(f"the {side} intro line does not fit the captions: {intro(p, side, chars)}")
    if p.get("checked") is not True:
        bad.append("not fact-checked (set checked only after reading the sources)")
    src = p.get("sources")
    if not isinstance(src, list) or any(not (isinstance(u, str) and u.startswith("https://")) for u in src):
        bad.append("sources must be a list of https links")
    elif len({registered_domain(u) for u in src}) < 2:
        bad.append("needs sources on at least 2 different sites")
    spoken = " ".join(p[k] for k in ("x", "y", "def_x", "def_y")) + " " + " ".join(
        chars.get(p["char_" + s].lower(), {}).get("display", "") for s in ("x", "y"))
    if N.BANNED.search(spoken):                              # diff / note may carry a clinical disclaimer: only the spoken words are checked
        bad.append("unsafe or off-brand word in a spoken line")
    return bad


def validate_hook(h: str) -> list[str]:
    from production import diffshort as D
    if HOOK_TOKENS.search(h):
        return ["unknown {token}"]
    bad = []
    for n in (3, 4):
        parts, _ = D.caption_plan(fill_hook(h, n), 3.0, D.HOOK_SIZES)
        if len(parts) > 2 or any(D.layout(x, D.HOOK_SIZES) is None for x in parts):
            bad.append(f"does not fit the hook captions with {n} pairs")
    if N.BANNED.search(h):
        bad.append("unsafe or off-brand word")
    return bad


def validate_cta(c: dict, rows: list[dict] | None = None) -> list[str]:
    """Niche A's sign-off rules, checked with every term pair of the bank (the {a} {b} names are the last pair's terms)."""
    rows = rows if rows is not None else bank()
    return N.validate_cta(c, [{"a": r["x"], "b": r["y"]} for r in rows])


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
    """Forget which pairs/photos/hooks/sign-offs were used (the bank is reusable)."""
    USED.unlink(missing_ok=True)


# ---- photos: an everyday scene for each card ---------------------------------------------------------------------------------------
def screen_photo(path: Path, term: str, scene: str, allow_text: bool = False) -> dict:
    """Local vision model: does the photo plausibly show the scene, with no text, logo, celebrity or cheesy stock acting? ok=False rejects it.
    When the model is unavailable the photo is accepted but flagged.
    allow_text=True (money/abstract concepts, where readable text is almost unavoidable): text alone does not reject; it is reported in `why`."""
    from PIL import Image
    from review import watcher
    try:
        im = Image.open(path).convert("RGB")
        im.thumbnail((640, 640))
        buf = io.BytesIO(); im.save(buf, "JPEG", quality=85)
        ans = watcher.ask([base64.b64encode(buf.getvalue()).decode()],
                          f"This photo will illustrate the word '{term}' on an educational video. Wanted: {scene}. Reply ONLY JSON: "
                          '{"fits": true/false, "text_or_watermark": true/false, "logo_or_brand": true/false, "famous_person": true/false, '
                          '"staged_gesture": true/false, "view": "clear"|"cluttered"|"dark"}. '
                          "fits = the photo plausibly shows what is wanted. text_or_watermark = ANY readable text, letters, numbers, a sign, "
                          "neon writing or a watermark. logo_or_brand = any brand logo. famous_person = a recognisable celebrity, actor, athlete "
                          "or politician. staged_gesture = cheesy stock-photo acting: pointing at the camera, thumbs up at the viewer, "
                          "exaggerated cartoon faces. view = clear if well lit and easy to read at a small size.", keep="20m")
    except Exception as e:
        return {"checked": False, "ok": True, "why": f"vision check unavailable: {str(e)[:60]}", "view": None}
    view = str(ans.get("view", "")).strip().lower() or None
    base = {"checked": True, "view": view}
    if ans.get("fits") is not True:
        return {**base, "ok": False, "why": "does not show the scene"}
    for k, why in (("text_or_watermark", "text or watermark"), ("logo_or_brand", "a logo"), ("famous_person", "a famous person"),
                   ("staged_gesture", "cheesy staged gesture")):
        if ans.get(k) is True:
            if k == "text_or_watermark" and allow_text:
                return {**base, "ok": True, "why": "approved (has readable text)"}
            return {**base, "ok": False, "why": why}
    return {**base, "ok": True, "why": "model approved the scene"}


def fetch_scene(term: str, query: str, dest: Path, taken: set[str], log=print, tries: int = 5,
                allow_text: bool = False) -> dict | None:
    """Best usable Pexels photo for one card: {file, id, credit, checked, why}; None when none passes (the card then uses the chalk version)."""
    try:
        cands = [c for c in N.search_photos(query) if c["id"] not in taken and c.get("w", 0) >= 800 and not BAD_ALT.search(c["alt"])]
    except Exception as e:
        log(f"  pexels search failed for '{query}': {str(e)[:70]}")
        return None
    best, tried = None, 0
    for c in cands:
        if tried >= tries:
            break
        tmp = dest.with_name(f"{dest.stem}.cand{tried}.jpg")
        if not N._download(c["src"], tmp):
            continue
        tried += 1
        v = screen_photo(tmp, term, query, allow_text=allow_text)
        if not v["ok"] or N.is_grayscale(tmp) or N.is_dull(tmp):
            log(f"  skipped a '{term}' photo: {v['why'] if not v['ok'] else 'grey, dark or washed out'}")
            tmp.unlink(missing_ok=True)
            continue
        score = 2 if v.get("view") == "clear" else 0
        if best is None or score > best["score"]:
            if best:
                Path(best["file"]).unlink(missing_ok=True)
            best = {"file": str(tmp), "id": c["id"], "score": score, "checked": v["checked"], "why": v["why"],
                    "credit": f"Photo by {c['photographer']} on Pexels ({c['url']})"}
        else:
            tmp.unlink(missing_ok=True)
        if best["score"] >= 2 and best["checked"]:
            break
    if not best:
        return None
    Path(best["file"]).replace(dest)
    best["file"] = str(dest)
    return best


def art_file(p: dict, side: str, attempt: int) -> Path:
    return ART_DIR / f"{N.slug(pair_key(p))}_{side}{attempt}.png"


def char_look(name: str, chars: dict | None = None) -> str:
    """What the character drawing is told to draw: the character's visual description (costume, hair, props) when the bank has one,
    else just the name. A name alone gives a generic face for most characters."""
    c = (chars or characters())[name.lower()]
    return c.get("look") or c["display"]


def char_file(p: dict, side: str, attempt: int) -> Path:
    import hashlib
    tag = hashlib.sha1(char_look(p["char_" + side]).encode()).hexdigest()[:6]   # a new description draws a new picture
    return ART_DIR / f"{N.slug(pair_key(p))}_{side}_char{attempt}_{tag}.png"


def draw_arts(rows: list[dict], log=print) -> dict:
    """Generate the chalk drawings for every card of a video in one GPU session, then free the GPU. Returns {(pair key, side): [png, ...]}.
    Empty when ComfyUI or the model is missing (the cards then use photos)."""
    from production import a2_gen as G
    if not G.require(log, "the A2 drawn cards"):                     # starts ComfyUI; stops the build unless --allow-photos
        return {}
    arts = {}
    try:
        from production import a2_art
        for r in rows:
            for side in ("x", "y"):
                if a2_art.still_for(display(r["char_" + side])):
                    continue                                            # the human's picture is used: no drawing needed
                who = display(r["char_" + side])
                for i in range(ART_TRIES):                              # the famous character itself (cartoon), one card per side
                    try:
                        arts.setdefault((pair_key(r), side + "c"), []).append(
                            G.generate(char_look(r["char_" + side]), char_file(r, side, i), i, size=G.CHAR_SIZE, style="character"))
                    except Exception as e:
                        log(f"  drawing of {who} failed: {str(e)[:90]}")
                        break
                if arts.get((pair_key(r), side + "c")):
                    continue
                got = arts.setdefault((pair_key(r), side), [])
                for i in range(ART_TRIES):
                    try:
                        got.append(G.generate(r["art_" + side], art_file(r, side, i), i))
                    except Exception as e:
                        log(f"  drawing for '{r[side]}' failed: {str(e)[:90]}")
                        break
    finally:
        G.free()
    return arts


def pick_art(p: dict, side: str, cands: list[Path], dest: Path, log=print) -> dict | None:
    """First drawing the vision check passes, copied to dest: {file, checked, why}; None when none passes."""
    from production import a2_gen as G
    for c in cands:
        v = G.screen_art(c, p[side], p["art_" + side])
        if v["ok"]:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(Path(c).read_bytes())
            return {"file": str(dest), "checked": v["checked"], "why": v["why"]}
        log(f"  skipped a '{p[side]}' drawing: {v['why']}")
    return None


def prepare_pair(p: dict, img_dir: Path, taken: set[str], chars: dict, log=print, arts: dict | None = None) -> dict:
    """Pair dict for diffshort.build_v2: a/b = the two words (card labels), a_img/b_img = the drawn cards. Never fails: each card is the
    generated drawing if one passes, else a Pexels photo, else the chalk icon card (with a CHECK flag)."""
    from production import a2_art, a2_gen
    out = dict(a=label(p, "x"), b=label(p, "y"), key=pair_key(p), credits=[], flags=[], photo_ids=[])
    for side, slot in (("x", "a"), ("y", "b")):
        term, who = p[side], display(p["char_" + side], chars)
        still = a2_art.still_for(who)
        if still:                                                       # the human's picture of the character: the reference-Short card
            out[slot + "_img"] = str(a2_art.make_still_card(still, img_dir / f"{N.slug(term)}_card.jpg"))
            out["flags"].append(f"{term}: picture of {who} supplied by the human ({still.name}); check the rights before posting")
            continue
        for c in (arts or {}).get((pair_key(p), side + "c"), []):       # the cartoon of the famous character (the reference-Short card)
            v = a2_gen.screen_character(c, who)
            if v["ok"]:
                if a2_gen.LICENSE not in out["credits"]:
                    out["credits"].append(a2_gen.LICENSE)
                out["flags"].append(f"{term}: cartoon of {who}" + ("" if v["checked"] else f" not machine-checked ({v['why']}), eyeball it"))
                out[slot + "_img"] = str(a2_art.make_still_card(c, img_dir / f"{N.slug(term)}_card.jpg"))
                break
            log(f"  skipped a cartoon of {who}: {v['why']}")
            if v["why"] in ("a logo", "readable words") and not out.get(slot + "_near"):
                out[slot + "_near"] = (c, v["why"])                    # right character, small doubt (a tie crest read as a logo)
        near = out.pop(slot + "_near", None)
        if not out.get(slot + "_img") and near and p.get("char_" + side):
            # a card named after a character never falls back to a stock photo of a stranger (a real person labelled "Draco Malfoy",
            # 2026-12-19): the cartoon that only tripped the logo/words check is used and flagged for an eyeball instead
            out["flags"].append(f"{term}: cartoon of {who} used although the vision check saw {near[1]}; eyeball it")
            out[slot + "_img"] = str(a2_art.make_still_card(near[0], img_dir / f"{N.slug(term)}_card.jpg"))
        if out.get(slot + "_img"):
            continue
        art = pick_art(p, side, (arts or {}).get((pair_key(p), side), []), img_dir / f"{N.slug(term)}_art.png", log)
        if art:
            if a2_gen.LICENSE not in out["credits"]:
                out["credits"].append(a2_gen.LICENSE)
            if not art["checked"]:
                out["flags"].append(f"{term}: drawing not machine-checked ({art['why']}), eyeball it")
            out[slot + "_img"] = str(a2_art.make_card(who, p["icon_" + side], None, img_dir / f"{N.slug(term)}_card.jpg", art=art["file"]))
            continue
        if (arts or {}).get((pair_key(p), side + "c")):
            # the character was drawn but no cartoon passed: never a stock photo of real people under its name (three such cards on
            # 2026-12-21: McGonagall, Mr. Burns, the Sneetches). The chalk icon card stands in, and the build is told what to fix
            out["flags"].append(f"{term}: no cartoon of {who} passed, chalk icon card used; give {who} a clearer look in "
                                "config/niche_a2_characters.json and rebuild")
            out[slot + "_img"] = str(a2_art.make_card(who, p["icon_" + side], None, img_dir / f"{N.slug(term)}_card.jpg"))
            continue
        if arts:
            out["flags"].append(f"{term}: no drawing passed, photo used instead")
        ph = fetch_scene(term, p["scene_" + side], img_dir / f"{N.slug(term)}_photo.jpg", taken | set(out["photo_ids"]), log)
        if ph:
            out["credits"].append(ph["credit"]); out["photo_ids"].append(ph["id"])
            if not ph["checked"]:
                out["flags"].append(f"{term}: photo not machine-checked ({ph['why']}), eyeball it")
        else:
            out["flags"].append(f"{term}: no usable photo, chalk card used")
        out[slot + "_img"] = str(a2_art.make_card(who, p["icon_" + side], ph["file"] if ph else None, img_dir / f"{N.slug(term)}_card.jpg"))
    return out


# ---- the video -----------------------------------------------------------------------------------------------------------------
def order(pairs: list[dict], ref: bool = False) -> list[int]:
    """Spoken order: the debate pair last (it is the one the sign-off asks about), the rest as picked. ref = the reference Short's format:
    the pairs in the order given (it has no sign-off)."""
    idx = list(range(len(pairs)))
    if ref:
        return idx
    deb = [i for i in idx if pairs[i].get("debate")]
    return [i for i in idx if i not in deb[:1]] + deb[:1]


HEADER = "PAIR {k} OF {n}"                 # the one progress label of the series, on every pair beat
DEBATE_TAG = " · YOU DECIDE"               # added to the final pair, which is always a debate row


def header(k: int, n: int, debate: bool = False) -> str:
    return HEADER.format(k=k, n=n) + (DEBATE_TAG if debate else "")


def series_problems(pairs: list[dict], tl: list[dict]) -> list[str]:
    """The series rules every A2 Short must meet (checked after the build, on the pairs that were kept): the final pair is a debate row,
    and every pair beat carries PAIR k OF n in order, the last one tagged YOU DECIDE."""
    bad = []
    n = len(pairs)
    seq = order(pairs)
    if not n or not pairs[seq[-1]].get("debate"):
        bad.append("the final pair is not a debate row")
    for it in tl:
        if it.get("kind") in ("setup", "fact") and it.get("plaque"):
            k = seq.index(it["pair"]) + 1
            want = header(k, n, k == n and bool(pairs[it["pair"]].get("debate")))
            if it["plaque"]["label"] != want:
                bad.append(f"header '{it['plaque']['label']}' should be '{want}'")
                break
    return bad


def timeline(pairs: list[dict], hook: str, cta: dict | None = None) -> list[dict]:
    """Items for diffshort.build_v2. Item "pair" indexes `pairs`, so the debate pair can stay at index 0 (build_v2 drops pairs from the END
    when the video is too long) and still be spoken last."""
    from production import diffshort as D
    n = len(pairs)
    seq = order(pairs)
    out = [dict(text=fill_hook(hook, n), kind="hook", show="", pose="idle", raw_pose=True, pair=seq[0],
                plaque=dict(label="PSYCHOLOGY", big=f"{n} PAIRS", tone="gold", pop=True))]
    for k, i in enumerate(seq):
        p = pairs[i]
        label = header(k + 1, n, k == n - 1 and bool(p.get("debate")))
        out += [dict(text=p["say_x"], kind="setup", show="a", pose="explain", raw_pose=True, pair=i,
                     plaque=dict(label=label, big=p["a"].upper(), tone="gold", pop=True)),
                dict(text=p["say_y"], kind="setup", show="ab", pose="explain", raw_pose=True, pair=i,
                     plaque=dict(label=label, big=p["b"].upper(), tone="gold", pop=True)),
                dict(text=CATCH, kind="setup", show="ab", pose="shrug", raw_pose=True, pair=i, sfx="whoosh",
                     plaque=dict(label=label, big="?", tone="red", pop=True)),
                dict(text=p["def_x"], kind="fact", show="ab", pose="left", pair=i,
                     plaque=dict(label=label, big=p["a"].upper(), tone="green", pop=False)),
                dict(text=p["def_y"], kind="fact", show="ab", pose="right", pair=i,
                     plaque=dict(label=label, big=p["b"].upper(), tone="green", pop=False))]
    return out + D.outro_items([pairs[i] for i in seq], cta)


def one_sentence(p: dict) -> str:
    """The reference format's single spoken definition: config/niche_a2_one.json, else def_x then def_y."""
    try:
        got = json.loads((S.ROOT / "config" / "niche_a2_one.json").read_text(encoding="utf-8"))["one"].get(p["key"])
    except Exception:
        got = None
    return got or f"{p['def_x']} {p['def_y']}"


def halves(sentence: str) -> list[str]:
    """"<X> ..., while <Y> ..." -> ["<X> ...,", "while <Y> ..."], so card A is up while A is talked about and card B pops up for B.
    A sentence without ", while" stays whole (about card A); definitions_ref never hands such a one over."""
    i = sentence.find(", while ")
    return [sentence] if i < 0 else [sentence[:i + 1], sentence[i + 2:]]


def definitions_ref(p: dict) -> list[str]:
    """Always two spoken parts, one per card. A pair with no hand-written "..., while ..." sentence speaks def_x over card A then def_y over
    card B: glued into one line, card A stayed up and pointed at while B was explained (2026-12-22, all 7 pairs of a Short)."""
    two = halves(one_sentence(p))
    return two if len(two) == 2 else [p["def_x"], p["def_y"]]


def timeline_ref(pairs: list[dict], hook: str, cta: dict | None = None) -> list[dict]:
    """The reference Short's format (the human, 2026-12-18; watched https://youtube.com/shorts/lUpsVOM0UxI, 65 s, 7 pairs): no hook, no sign-off,
    no joke. Frame 0 is already "This is a psychopath." Per pair: "This is a X." (card A) / "This is a Y." (card B) / "So what's the
    difference?" / ONE sentence "<X> ..., while <Y> ...". The last sentence ends the video."""
    out = []
    for k, i in enumerate(order(pairs, ref=True)):
        p = pairs[i]
        label = header(k + 1, len(pairs), False)
        out += [dict(text=p["say_x"], kind="setup", show="a", pose="left", stick=True, pair=i,      # points at card A the whole line
                     plaque=dict(label=label, big=p["a"].upper(), tone="gold", pop=k > 0)),
                dict(text=p["say_y"], kind="setup", show="ab", pose="right", stick=True, pair=i,     # points at card B
                     plaque=dict(label=label, big=p["b"].upper(), tone="gold", pop=True)),
                dict(text=CATCH, kind="setup", show="ab", pose="shrug", raw_pose=True, pair=i,
                     plaque=dict(label=label, big="?", tone="red", pop=True)),
                *[dict(text=half, kind="fact", show="ab", pose=side, stick=True, pair=i,           # each half enlarges the card it talks about:
                       plaque=dict(label=label, big=f"{p['a']} / {p['b']}".upper(), tone="green", pop=False))   # A pops, then B
                  for half, side in zip(definitions_ref(p), ("left", "right"))]]
    return out


def make_title(pairs: list[dict]) -> str:
    parts = [f"{p['x']} vs {p['y']}" for p in (pairs[i] for i in order(pairs))]
    while parts:
        t = f"What's the difference? {', '.join(parts)} #psychology"
        if len(t) <= 100:
            return t
        parts.pop()
    return "What's the difference? Psychology words people mix up #psychology"


def pinned_comment(pairs: list[dict]) -> str:
    p = pairs[order(pairs)[-1]]
    return (f"Be honest: is {p['who_x']} really {p['x'].lower()}, and {p['who_y']} {p['y'].lower()}? "
            "Tell me which one I got wrong.")


def _description(hook: str, pairs: list[dict]) -> str:
    lines = [hook, ""]
    for p in (pairs[i] for i in order(pairs)):
        lines += [f"{p['x']} vs {p['y']}: {p['diff']}", "Sources: " + " ".join(p["sources"]), ""]
    lines += ["The characters are familiar examples to picture each idea, not diagnoses. This video is education, not medical advice.", ""]
    lines += ["Photo credits:"] + [c for p in pairs for c in p["credits"]] + ["", "#shorts #psychology #whatsthedifference"]
    return "\n".join(lines)


def plan_from(day: Path) -> list[list[str]]:
    """Pair keys of every video of an earlier run (read from its NN/meta.json), in video order: lets a rebuild reuse the same pairs."""
    out = []
    for d in sorted(Path(day).iterdir()):
        m = d / "meta.json"
        if d.is_dir() and d.name.isdigit() and m.exists():
            out.append([q["key"] for q in json.loads(m.read_text(encoding="utf-8"))["pairs"]])
    return out


def _pick(items: list, recent: list, key, rng: random.Random):
    seen = set(recent[-max(len(items) // 2, 1):])
    fresh = [x for x in items if key(x) not in seen] or items
    return rng.choice(fresh)


def choose(pool: list[dict], per: int, part: dict[str, set[str]] | None = None) -> tuple[list[dict], list[dict]]:
    """One video's rows from the front of `pool`: a debate row FIRST (it survives any length cut) then rows whose words are new to the video.
    `part` (cooldown.partners): rows that already shared a video are never put together again. Returns (chosen, rest of the pool)."""
    pool = list(pool)
    part = part or {}
    deb = next((r for r in pool if r.get("debate")), None)
    chosen = [deb] if deb else []
    if deb:
        pool.remove(deb)
    spare = []
    while len(chosen) < per and pool:
        r = pool.pop(0)
        if overlaps(r, chosen) or cooldown.clash(pair_key(r), [pair_key(q) for q in chosen], part):
            spare.append(r); continue
        chosen.append(r)
    return chosen, spare + pool


def stem(word: str) -> str:
    """narcissist / narcissism, introvert / introversion share a stem: they must not both appear in one video."""
    return N.slug(word)[:7]


def overlaps(r: dict, chosen: list[dict]) -> bool:
    """True when row r repeats a word (or its stem) or a character already in the video."""
    words = {stem(w) for q in chosen for w in (q["x"], q["y"])}
    who = {q[k].lower() for q in chosen for k in ("char_x", "char_y")}
    return bool({stem(r["x"]), stem(r["y"])} & words or {r["char_x"].lower(), r["char_y"].lower()} & who)


def make(count: int = 1, per_video: int | None = None, seed: int | None = None, log=print, plan: list[list[str]] | None = None,
         music_gain: float | None = None, hook: str | None = None) -> dict:
    """Build `count` Niche A2 review Shorts. Returns {'date', 'videos': [...], 'summary': path}. Nothing is queued or published.
    plan = explicit pair keys per video (see plan_from): those pairs are used as given, ignoring the used list.
    music_gain overrides the bed level (0 = no BGM); hook overrides the spoken hook for every video in the run."""
    from production import diffshort as D
    cfg = niches.load("a2")
    per = per_video or cfg["pairs_per_video"]
    rng = random.Random(seed)
    used = load_used()
    chars = characters()
    date = datetime.date.today().isoformat()
    day = BASE / date
    day.mkdir(parents=True, exist_ok=True)
    first = 1 + sum(1 for d in day.iterdir() if d.is_dir() and d.name.isdigit())
    if plan:
        count = len(plan)
    rows = bank()
    by_key = {pair_key(r): r for r in rows}
    gone = cooldown.blocked(used, date)                           # a row comes back after the cooldown, see production/cooldown.py
    pool = [r for r in rows if pair_key(r) not in gone and not validate_pair(r, chars)]
    rng.shuffle(pool)
    planned = {k for v in plan for k in v} if plan else set()
    taken = set(used["photos"])
    hooks = [h for h in cfg["hooks"] if not validate_hook(h)]
    ctas = [c for c in cfg["ctas"] if not validate_cta(c, rows)]
    ref = cfg.get("format") == "ref"                               # the reference Short's format: no hook, no sign-off, one sentence per pair
    tl_fn = timeline_ref if ref else timeline
    videos = []
    for v in range(count):
        no = first + v
        folder = day / f"{no:02d}"
        if plan:
            chosen = sorted((by_key[k] for k in plan[v] if k in by_key), key=lambda r: not r.get("debate"))   # debate first: survives cuts
            pool = [r for r in pool if pair_key(r) not in planned]
        else:
            chosen, pool = choose(pool, per, cooldown.partners(used))
        if len(chosen) < 2:
            videos.append({"no": no, "folder": str(folder), "status": "FAILED",
                           "why": "pair bank exhausted: add checked rows to config/niche_a2_pairs.json (or `niche a2 --reset`)"})
            continue
        pairs = []
        arts = draw_arts(chosen, log) if cfg.get("art", True) else {}
        for r in chosen:
            log(f"video {no:02d}: {r['x']} / {r['y']}")
            prep = prepare_pair(r, folder / "img", taken, chars, log, arts=arts)
            taken |= set(prep["photo_ids"])
            pairs.append(dict(prep, x=r["x"], y=r["y"], say_x=intro(r, "x", chars, like=not ref), say_y=intro(r, "y", chars, like=not ref), def_x=r["def_x"], def_y=r["def_y"], diff=r["diff"],
                              debate=bool(r.get("debate")), sources=list(r["sources"]), note=r.get("note", ""),
                              who_x=display(r["char_x"], chars), who_y=display(r["char_y"], chars)))
        hook = hook if hook is not None else _pick(hooks, used["hooks"], lambda x: x, rng)
        cta = _pick(ctas, used["ctas"], lambda c: c["title"], rng)
        try:
            from review import watcher
            watcher.unload()                                      # free the GPU before voice + render
        except Exception:
            pass
        from production import a2_sync
        a2_sync.report.clear()
        try:
            mg = (0.0 if ref else MUSIC_GAIN) if music_gain is None else music_gain   # the reference format: NO background music, voice + sfx only (the human, 2026-12-18)
            r = D.build_v2(f"niche_a2_{date}_{no:02d}", pairs, hook, brand=cfg["brand"], music_gain=mg, max_sec=cfg["max_sec"],
                           out_dir=folder, cta=cta, timeline=tl_fn, wall=cfg.get("wall"), speeds=REF_SPEEDS if ref else SPEEDS, badge="VS", align=a2_sync.align,
                           marie=None if ref else "tag")                            # solo comparison; Marie may tag the very end
        finally:
            a2_sync.release()
        built = pairs[:r["pairs_used"]]
        r["qc"] = list(r["qc"]) + [{"severity": "fail", "detail": f"series rule: {b}"} for b in ([] if ref else series_problems(built, timeline(built, hook, cta)))]
        sync = {"lines_split": len(a2_sync.report), "unmatched": sum(1 for x in a2_sync.report if not x["ok"]), "lines": list(a2_sync.report)}
        if sync["unmatched"]:
            for p in built[:1]:
                p["flags"].append(f"captions: {sync['unmatched']} line(s) could not be matched to the voice, timed by estimate")
        fails = [i for i in r["qc"] if i.get("severity") == "fail"]
        status = "OK" if not fails and r["seconds"] <= max(58, cfg["max_sec"]) else "FAILED QC"
        spoken_hook = fill_hook(hook, len(built))
        notes = [f"{p['x']} / {p['y']}: {p['note']}" for p in built if p["note"]]
        meta = {"no": no, "date": date, "status": status, "seconds": r["seconds"], "hook": spoken_hook, "cta": r.get("cta") or {"title": cta["title"]},
                "title": make_title(built), "description": _description(spoken_hook, built), "pinned_comment": pinned_comment(built),
                "category": "Education", "qc": r["qc"], "notes": notes, "caption_sync": sync,
                "pairs": [{k: p[k] for k in ("x", "y", "a", "b", "key", "say_x", "say_y", "def_x", "def_y", "diff", "debate", "sources", "credits", "flags")}
                          for p in (built[i] for i in order(built, ref))],
                "unused_pairs": [p["key"] for p in pairs[r["pairs_used"]:]],
                "marie": r.get("marie") or []}
        (folder / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
        N._tidy(folder); N._contact(folder); N._photo_sheet(folder, built)
        meta["file"] = N.save_as_title(folder, meta["title"])
        N.save_4k(folder, meta)                                         # the 4K upload copy (every niche, 2026-12-19)
        (folder / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
        if status == "OK":
            used["pairs"] += [p["key"] for p in built if p["key"] not in used["pairs"]]
            used["photos"] += [i for p in built for i in p["photo_ids"]]
            used["hooks"].append(hook)
            used["ctas"].append(cta["title"])
            used["videos"].append({"date": date, "no": no, "pairs": [p["key"] for p in built]})
            save_used(used)
        else:
            pool = [x for x in chosen if pair_key(x) not in cooldown.blocked(used, date)] + pool    # a failed video does not use up its pairs
        videos.append({"no": no, "folder": str(folder), "status": status, "seconds": r["seconds"], "title": meta["title"],
                       "file": meta.get("file", "short.mp4"), "hook": spoken_hook,
                       "cta": meta["cta"], "pairs": [f"{p['x']} / {p['y']}" for p in (built[i] for i in order(built, ref))], "notes": notes,
                       "flags": [f for p in built for f in p["flags"]], "qc_fails": [i["detail"] for i in fails]})
    summary = day / "summary.md"
    summary.write_text(_summary(date, _all_videos(day, videos)), encoding="utf-8")
    return {"date": date, "videos": videos, "summary": str(summary)}


def _all_videos(day: Path, this_run: list[dict]) -> list[dict]:
    have = {v["no"] for v in this_run}
    out = list(this_run)
    for d in sorted(day.iterdir()):
        m = d / "meta.json"
        if d.is_dir() and d.name.isdigit() and int(d.name) not in have and m.exists():
            x = json.loads(m.read_text(encoding="utf-8"))
            out.append({"no": x["no"], "folder": str(d), "status": x["status"], "seconds": x["seconds"], "title": x["title"],
                        "file": x.get("file", "short.mp4"), "hook": x.get("hook", ""),
                        "cta": x.get("cta") or {}, "pairs": [f"{q['x']} / {q['y']}" for q in x["pairs"]], "notes": x.get("notes", []),
                        "flags": [f for q in x["pairs"] for f in q["flags"]], "qc_fails": [i["detail"] for i in x["qc"] if i.get("severity") == "fail"]})
    return sorted(out, key=lambda v: v["no"])


def _summary(date: str, videos: list[dict]) -> str:
    out = [f"# Niche A2 review - {date}", "", "Review only: nothing is queued or published. Read each definition and its sources, watch each video, "
           "then say which to approve.", ""]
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
        out += [f"- NOTE: {n}" for n in v.get("notes", [])] + [f"- CHECK: {f}" for f in v["flags"]] + [f"- QC FAIL: {d}" for d in v["qc_fails"]] + [""]
    return "\n".join(out)
