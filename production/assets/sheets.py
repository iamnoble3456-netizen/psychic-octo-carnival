"""The sheets the human makes in Nano Banana (config/sheets.json): one prompt per sheet, the reference pictures to attach, and the
human's pages assets/identity/sheets/<ID>.md, one per sheet, listed in assets/identity/sheets/README.md (python cli.py assets prompts).

A sheet is ONE row of figures on flat green. Sheets marked `sequence` are the key frames of one movement in order: the app plays them
like a flip-book (each drawing held a few frames, small moves in between), so a character can walk, drink, pick up a phone or bow
without any video model."""
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

from config import settings as S

FILE = S.ROOT / "config" / "sheets.json"
DIR = S.ROOT / "assets" / "identity" / "sheets"
OLD_DOC = S.ROOT / "assets" / "identity" / "SHEETS.md"       # the first all-in-one list, replaced by one page per sheet
INBOX = S.ROOT / "assets" / "inbox" / "sheets"
REF_SRC = {"prof": S.ROOT / "assets" / "teacher2" / "idle.png", "marie": S.ROOT / "assets" / "rig" / "marie" / "idle.png"}
GREEN = (0, 255, 0)
REDO_FILE = S.ROOT / "config" / "redo_batches.json"   # the frozen combined redo sheets (python cli.py assets redo)
PER_REDO = 5                                          # figures per combined redo sheet
# each figure's own view on a combined redo sheet (its figures come from sheets with different views)
VIEW_SHORT = {"front": "Facing the viewer (front or a slight three-quarter turn); an arm that points or reaches goes toward the "
                       "RIGHT side of the picture.",
              "right": "Body in three-quarter side view, facing and moving toward the RIGHT side of the picture; the arm and the leg "
                       "NEARER to the viewer are drawn on top of the body.",
              "back": ""}


def load() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))


def sheet(sid: str, cat: dict | None = None) -> dict:
    cat = cat or load()
    s = next((s for s in cat["sheets"] if s["id"] == sid), None)
    return s if s is not None else batch_sheet(sid, cat)


# ---------------------------------------------------------------- combined redo sheets
# A figure that came out wrong is not made again on its own sheet (every try costs the human a credit): it is noted in its sheet's
# "missing" ({figure id: {"why": what was wrong, "add": optional words for the combined sheet}}), and when the human has sent all
# the sheets, `assets redo` puts every noted figure of a character on combined sheets R1, R2... (up to PER_REDO figures each).

def missing(cat: dict | None = None, now: bool = False) -> list[tuple[str, str, str]]:
    """Every noted wrong figure: (sheet id, character, figure id), in sheet order. now: only those for the next combined redo
    (a note with "later" waits for a later round: the human has few credits, the important figures go first)."""
    cat = cat or load()
    return [(s["id"], s["char"], fid) for s in cat["sheets"] for fid, _ in s["frames"]
            if fid in s.get("missing", {}) and not (now and s["missing"][fid].get("later"))]


def plan_redo(cat: dict | None = None) -> list[dict]:
    """Freeze the combined redo sheets from the noted figures into config/redo_batches.json (ids stay fixed while they are made)."""
    cat = cat or load()
    out = []
    for ch in dict.fromkeys(c for _, c, _ in missing(cat, now=True)):
        groups = {}                                      # one sheet's figures stay together (the steps of one walk must differ
        for sid, c, fid in missing(cat, now=True):       # from each other, so they are drawn side by side)
            if c == ch:
                groups.setdefault(sid, []).append([sid, fid])
        parts = [g[i:i + PER_REDO] for g in groups.values() for i in range(0, len(g), PER_REDO)]
        bins = []                                        # fewest sheets = fewest credits: biggest groups first, each into the
        for part in sorted(parts, key=len, reverse=True):   # first sheet with room
            home = next((b for b in bins if len(b) + len(part) <= PER_REDO), None)
            if home is None:
                bins.append(home := [])
            home += part
        order = [sid for sid, _, _ in missing(cat)]
        out += [sorted(b, key=lambda f: order.index(f[0])) for b in bins]
    first = 1 + max([int(b["id"][1:]) for b in redo_batches()] + [0])   # new numbers: old R pictures keep their names
    out = [{"id": f"R{first + i}", "char": next(s["char"] for s in cat["sheets"] if s["id"] == b[0][0]), "figures": b}
           for i, b in enumerate(out) if b]
    REDO_FILE.write_text(json.dumps({"batches": out}, indent=1) + "\n", encoding="utf-8")
    return out


def redo_batches() -> list[dict]:
    return json.loads(REDO_FILE.read_text(encoding="utf-8"))["batches"] if REDO_FILE.exists() else []


def batch_sheet(bid: str, cat: dict | None = None) -> dict:
    """A combined redo sheet as a sheet: its figures, each with its own view and what went wrong last time."""
    cat = cat or load()
    b = next((b for b in redo_batches() if b["id"] == bid), None)
    if b is None:
        raise StopIteration(f"no sheet {bid}")
    frames, check, props, origin = [], [], [], {}
    views = {next(s for s in cat["sheets"] if s["id"] == sid).get("view", "front") for sid, _ in b["figures"]}
    one_view = views.pop() if len(views) == 1 and b["char"] != "props" else None   # all the same view: said once, in the rules
    for sid, fid in b["figures"]:
        src = next(s for s in cat["sheets"] if s["id"] == sid)
        m = src.get("missing", {}).get(fid, {})
        view = "" if b["char"] == "props" or one_view else VIEW_SHORT[src.get("view", "front")]
        desc = dict(src["frames"])[fid]
        frames.append([fid, " ".join(x for x in (view, desc, m.get("add", "")) if x)])
        check.append(f"`{fid}` (from {sid}): last time {m['why']}" if m.get("why") else f"`{fid}` (from {sid})")
        props += [p for p in src.get("props", []) if p not in props]
        origin[fid] = sid
    loose = any(next(s for s in cat["sheets"] if s["id"] == sid).get("keep_loose") for sid in origin.values())
    return {"id": bid, "char": b["char"], "wave": 0, "batch": True, "one_view": one_view, "keep_loose": loose, "origin": origin, "props": props,
            "name": "Combined redo", "frames": frames, "check": check,
            "status": "done" if all(not next(s for s in cat["sheets"] if s["id"] == origin[f]).get("missing", {}).get(f)
                                    for f in origin) else "",
            "goal": (f"{len(frames)} separate cartoon props side by side, each exactly as written for it." if b["char"] == "props" else
                     f"A character sheet of {cat['chars'][b['char']]['name']}: {len(frames)} separate poses side by side. They are NOT "
                     "one movement: each figure is its own pose, exactly as written for it.")}


def _inbox(s: dict) -> Path:
    """Where the human saves a sheet: combined redo sheets go in the redo folder."""
    return INBOX / ("redo" if s.get("batch") else "") / f"{s['id']}.png"


def _mark_made(s: dict, fid: str, src: Path) -> None:
    """A figure of a combined redo sheet passed and was imported: it is no longer missing on its own sheet."""
    raw = FILE.read_text(encoding="utf-8")
    cat = json.loads(raw)
    home = next(x for x in cat["sheets"] if x["id"] == s["origin"][fid])
    home.get("missing", {}).pop(fid, None)
    try:
        rel = src.resolve().relative_to(INBOX.resolve()).as_posix()
    except ValueError:
        rel = src.name
    home.setdefault("takes", {})[fid] = rel
    if not home.get("missing"):
        home.pop("missing", None)
        home["status"] = "done"
    FILE.write_text(json.dumps(cat, indent=1, ensure_ascii=False) + ("\n" if raw.endswith("\n") else ""), encoding="utf-8")


def prompt(s: dict, cat: dict | None = None) -> str:
    """The full Nano Banana prompt for ONE sheet, text only (the human pastes it into Nano Banana Pro on Viggle and attaches nothing):
    what it is, who (described in words), each figure, the rules."""
    cat = cat or load()
    n = len(s["frames"])
    L = [s["goal"], ""]
    if s["char"] != "props":
        c = cat["chars"][s["char"]]
        L += [f"CHARACTER: {c['name']}, drawn exactly like this, the SAME in every figure (same face, hair, glasses, clothes, "
              "colours and proportions):"]
        L += [f"- {x}" for x in c["identity"]] + [""]
    L += [f"THE {n} FIGURES, in one row from left to right:"]
    L += [f"{i + 1}. {d}" for i, (_, d) in enumerate(s["frames"])] + [""]
    rules = list(s.get("rules", []))
    if s.get("batch") and s["char"] != "props":
        rules += [f"The {p} is {cat['props'][p]}." for p in s.get("props", [])]
        rules += [VIEW_SHORT[s["one_view"]] if s.get("one_view") else
                  "Each figure's view is written at the start of its own line; follow it for that figure only."]
    elif s.get("sequence"):
        rules.insert(0, "These are the key frames of ONE continuous movement, like an animation sprite sheet: each figure is the next "
                        "moment of the same action, so played in order they look like a smooth video. Same size in every frame.")
    if not s.get("rules") and not s.get("batch"):                      # a sheet's own rules already say how its props look
        rules += [f"The {p} is {cat['props'][p]}." for p in s.get("props", []) if s["char"] != "props"]
    if s["char"] == "props":
        rules += ["Style: a clean children's cartoon, thick dark-brown outlines, flat cel shading, bright clean colours.",
                  f"Exactly {n} separate objects in ONE horizontal row, standing on one invisible line near the bottom, even gaps, "
                  "nothing touching or overlapping, nothing cut off."]
    else:
        rules += ([] if s.get("batch") else [cat["views"][s.get("view", "front")]]) + [
                  f"Exactly {n} full-body figures in ONE horizontal row, all drawn at the same scale, each about 80% of the picture "
                  "height: the whole body from the top of the hair to the soles of the shoes, the feet of all figures on the same "
                  "invisible line near the bottom, nothing cut off at the edges. Above the heads there is only a thin strip of plain "
                  "empty green. A wide strip of empty green between every two figures: no hand, elbow, foot, "
                  "hair or object reaches into the next figure's space, figures never touch or overlap."]
    rules += ["Background: one flat pure chroma-key green (#00FF00) everywhere. No floor, no shadow under the feet, no gradient, "
              "no texture, no text, no numbers, no labels, no border, no logos, nothing else in the picture.",
              "Nothing in the figures or objects is green (no green liquid, leaves, clothes or bubbles): green is cut away with the "
              "background, so a green thing would vanish.",
              "Glass, water, lenses and goggles are drawn as solid cartoon shapes, never see-through: the background must not show "
              "through anything.",
              "No speech bubbles, no written words, no letters, no sound-effect words, no motion lines, no ring lines, no "
              "exclamation marks anywhere.",
              "Each figure is drawn exactly ONCE, in the one row: no second, faded, cut-off or see-through copy of a head, hair "
              "or body above, behind or next to any figure. The top edge of the picture is plain green, nothing else anywhere.",
              "Wide picture, aspect ratio 16:9, the highest resolution (4K)."]
    L += ["RULES:"] + [f"- {r}" for r in rules]
    return "\n".join(L)


def make_refs() -> dict:
    """Clean reference pictures to attach in Nano Banana: the character's idle pose, large, on flat green."""
    out = {}
    for ch, src in REF_SRC.items():
        dst = S.ROOT / load()["chars"][ch]["ref"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        im = Image.open(src).convert("RGBA")
        k = 1400 / im.height
        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
        bg = Image.new("RGB", (1536, 1536), GREEN)
        bg.paste(im, ((bg.width - im.width) // 2, (bg.height - im.height) // 2), im)
        bg.save(dst)
        out[ch] = dst
    return out


def _who(s: dict, cat: dict) -> str:
    return "props" if s["char"] == "props" else cat["chars"][s["char"]]["name"]


def sheet_md(s: dict, cat: dict | None = None) -> str:
    """One sheet's own page: what to attach, the settings, the prompt, what to check, where to save."""
    cat = cat or load()
    f = cat["format"]
    n = len(s["frames"])
    L = [f"# {s['id']}: {s['name']} ({_who(s, cat)}{', animation' if s.get('sequence') else ''})", ""]
    st = s.get("status", "")
    if s.get("missing"):
        L += [f"> **Do not make this sheet again.** Still wrong: {', '.join(f'`{x}`' for x in s['missing'])} ({st[5:].strip()}). "
              "They go on a combined redo sheet with the other wrong figures, made when all the sheets are done "
              "([README](README.md)).", ""]
    elif s.get("batch") and st == "done":
        L += ["> Done: every figure on it is imported. Nothing to do here.", ""]
    elif s.get("batch"):
        L += ["> **Combined redo sheet**: the figures that came out wrong on their own sheets, made together in one go.", ""]
    elif st.startswith("redo"):
        L += [f"> **MAKE THIS SHEET AGAIN.** Last time: {st[5:].strip()}. The prompt below is fixed for it; use it as it is now.", ""]
    elif st == "done":
        L += ["> Done and imported. Nothing to do here.", ""]
    L += [s["goal"], "",
         "## 1. Attach"]
    L += ["- Nothing. Paste only the prompt below: it describes the character in words."]
    L += ["", "## 2. Settings", f"- Aspect ratio: **{f['aspect']}**", f"- Resolution: **{f['resolution']}**", "",
          "## 3. Prompt (copy all of it)", "", "```text", prompt(s, cat), "```", "",
          "## 4. Check before you send",
          f"- Exactly **{n}** figures in one row, in this order: " + ", ".join(f"{i + 1} `{fid}`" for i, (fid, _) in enumerate(s["frames"])),
          "- Same face, hair, glasses and clothes as the reference in every figure." if s["char"] != "props" else "- Same cartoon style as the characters.",
          "- Nothing cut off at the edges; figures do not touch; flat green behind everything; no text or logos."]
    L += [f"- {x}" for x in s.get("check", [])]
    if s.get("tip"):
        L += ["", f"**Tip:** {s['tip']}"]
    L += ["", "## 5. Save as", f"`assets/inbox/sheets/{'redo/' if s.get('batch') else ''}{s['id']}.png` (or just send it to me). I check every figure against this page and "
          "keep every figure that is right, even when another one is wrong, so a figure that already came out right never has to be "
          "made again.", ""]
    return "\n".join(L)


def _status(s: dict) -> str:
    st = s.get("status", "")
    if s.get("missing"):
        return "**REDO** " + ", ".join(f"`{x}`" for x in s["missing"]) + " (combined redo)"
    return "**REDO**: " + st[5:].strip() if st.startswith("redo") else ("done" if st == "done" else "to make")


def index_md(cat: dict | None = None) -> str:
    cat = cat or load()
    L = ["# Nano Banana sheets: one at a time", "",
         "Each sheet has its own page with its own prompt. Do them in this order (wave 1 first: it is what the next videos need). "
         "Generated from `config/sheets.json` by `python cli.py assets prompts`; do not edit these pages by hand.", ""]
    for wave in sorted({s["wave"] for s in cat["sheets"]}):
        ss = [s for s in cat["sheets"] if s["wave"] == wave]
        L += [f"## Wave {wave} ({len(ss)} sheets)", "", "| Sheet | What | Who | Figures | Status |", "|---|---|---|---|---|"]
        L += [f"| [{s['id']}]({s['id']}.md) | {s['name']}{' (animation)' if s.get('sequence') else ''} | {_who(s, cat)} | {len(s['frames'])} | "
              f"{_status(s)} |" for s in ss]
        L += [""]
    miss = missing(cat)
    if miss:
        L += [f"## Noted for the combined redo ({len(miss)} figures)", "",
              "Wrong figures are not made again one sheet at a time: when all the sheets are done, `python cli.py assets redo` puts "
              "them together on combined redo sheets (fewer credits). Figures marked *later* wait for a later round.", "",
              "| Sheet | Figure | What was wrong | Round |", "|---|---|---|---|"]
        L += [f"| [{sid}]({sid}.md) | `{fid}` | {sheet(sid, cat)['missing'][fid].get('why', '')} | "
              f"{'*later*' if sheet(sid, cat)['missing'][fid].get('later') else 'next'} |" for sid, _, fid in miss]
        L += [""]
    bs = redo_batches()
    if bs:
        L += ["## Combined redo sheets", "", "| Sheet | Who | Figures | Status |", "|---|---|---|---|"]
        for b in bs:
            bb = batch_sheet(b["id"], cat)
            L += [f"| [{b['id']}]({b['id']}.md) | {_who(bb, cat)} | {', '.join(f'`{f}`' for f, _ in bb['frames'])} | "
                  f"{'done' if bb['status'] == 'done' else 'to make'} |"]
        L += [""]
    return "\n".join(L)


def write_doc() -> Path:
    """assets/identity/sheets/README.md (the list) + one <ID>.md per sheet + the reference pictures."""
    cat = load()
    make_refs()
    INBOX.mkdir(parents=True, exist_ok=True)
    DIR.mkdir(parents=True, exist_ok=True)
    for s in cat["sheets"]:
        (DIR / f"{s['id']}.md").write_text(sheet_md(s, cat), encoding="utf-8")
    for b in redo_batches():
        (DIR / f"{b['id']}.md").write_text(sheet_md(batch_sheet(b["id"], cat), cat), encoding="utf-8")
    keep = {f"{s['id']}.md" for s in cat["sheets"]} | {f"{b['id']}.md" for b in redo_batches()} | {"README.md"}
    for old in DIR.glob("*.md"):                                       # a sheet removed from the plan loses its page
        if old.name not in keep:
            old.unlink()
    (DIR / "README.md").write_text(index_md(cat), encoding="utf-8")
    if OLD_DOC.exists():
        OLD_DOC.unlink()
    return DIR / "README.md"


def problems(cat: dict | None = None) -> list[str]:
    cat = cat or load()
    bad, seen = [], set()
    for s in cat["sheets"]:
        if s["id"] in seen:
            bad.append(f"{s['id']}: duplicate sheet id")
        seen.add(s["id"])
        if s["char"] not in (*cat["chars"], "props"):
            bad.append(f"{s['id']}: unknown character {s['char']}")
        if not s.get("goal"):
            bad.append(f"{s['id']}: needs a goal (the first line of its prompt)")
        if not 3 <= len(s["frames"]) <= 5:
            bad.append(f"{s['id']}: needs 3-5 figures (more do not fit side by side at a sharp size)")
        ids = [fid for fid, _ in s["frames"] + s.get("kept", [])]
        if len(set(ids)) != len(ids):
            bad.append(f"{s['id']}: figure ids repeat")
        st = s.get("status", "")
        if st and st != "done" and not (st.startswith("redo: ") and len(st) > 10):
            bad.append(f"{s['id']}: status is 'done' or 'redo: <what was wrong>'")
        ids_here = [fid for fid, _ in s["frames"]]
        for fid, m in s.get("missing", {}).items():
            if fid not in ids_here:
                bad.append(f"{s['id']}: missing figure {fid} is not on the sheet")
            elif not (isinstance(m, dict) and m.get("why")):
                bad.append(f"{s['id']}: missing {fid} needs {{\"why\": what was wrong}}")
            elif re.search(r"\bfigures? \d", dict(s["frames"])[fid] + " " + m.get("add", ""), re.I):
                bad.append(f"{s['id']}: {fid} speaks of another figure by number; on a combined sheet the numbers change")
        if s.get("missing") and not st.startswith("redo: "):
            bad.append(f"{s['id']}: has missing figures, so its status is 'redo: <what was wrong>'")
        for p in s.get("props", []):
            if p not in cat["props"]:
                bad.append(f"{s['id']}: unknown prop {p}")
    for ch in cat["chars"]:
        ids = [fid for s in cat["sheets"] if s["char"] == ch for fid, _ in s["frames"]]
        dup = {i for i in ids if ids.count(i) > 1}
        if dup:
            bad.append(f"{ch}: the same figure id on two sheets: {sorted(dup)}")
    return bad


# ---------------------------------------------------------------- checking and cutting a sheet the human sent

def label(mask: np.ndarray) -> tuple[np.ndarray, int]:
    """Connected parts of a boolean mask (8-neighbour), by row runs + union-find (no scipy/opencv here)."""
    H, W = mask.shape
    parent = [0]

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    runs_prev, runs_all = [], []
    for y in range(H):
        row = mask[y]
        d = np.diff(np.concatenate(([0], row.astype("int8"), [0])))
        starts, ends = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
        cur = []
        j = 0
        for x0, x1 in zip(starts, ends):
            lab = len(parent)
            parent.append(lab)
            while j < len(runs_prev) and runs_prev[j][1] < x0:          # previous runs that end before this one (minus the diagonal)
                j += 1
            k = j
            while k < len(runs_prev) and runs_prev[k][0] <= x1:         # overlaps (8-neighbour: x0-1 .. x1)
                a, b = find(lab), find(runs_prev[k][2])
                if a != b:
                    parent[max(a, b)] = min(a, b)
                k += 1
            cur.append((x0, x1, lab))
            runs_all.append((y, x0, x1, lab))
        runs_prev = cur
    roots, out = {}, np.zeros((H, W), dtype="int32")
    for y, x0, x1, lab in runs_all:
        r = find(lab)
        out[y, x0:x1] = roots.setdefault(r, len(roots) + 1)
    return out, len(roots)


OLIVE_TO_INK = {"marie"}       # characters with no olive in their own colours; the prof's dark grey-brown trousers (75,70,55) ARE
                               # olive, and recolouring them left black blotches all over his legs (P05)


def olive_to_ink(t: np.ndarray) -> np.ndarray:
    """Half-keyed green screen caught inside the drawing (the gap in Marie's curled fingers, M01) keeps a dark olive tint, and the
    hole filling then makes it solid: a smudge that looks like something in her hand. Nothing on a sheet is green or olive (the
    prompt forbids green; her gold brooch is much redder), so olive pixels are recoloured to the outline ink, keeping their alpha:
    the gap reads as part of the line. Faint pure-green fringe pixels (12,38,0 at 19% alpha) go the same way. Character sheets
    only: a props sheet may hold a teal plant."""
    rgb = t[..., :3].astype("int32")
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    olive = (t[..., 3] > 0) & (np.maximum(r, g) < 200) & (((np.abs(r - g) <= 14) & (g - b >= 12)) | ((g >= r + 8) & (g >= b + 12)))
    if not olive.any():
        return t
    t = t.copy()
    from production import teacher2
    t[..., :3][olive] = teacher2.OUTLINE
    return t


HAIR_GAP = 250     # a pocket of screen this small inside white/grey hair (P05 behind_back) is a gap between strands: the bake
                   # inks its edge into a dark blob, so it is filled with the hair colour


def green_cast_spots(t: np.ndarray, khaki_boxes=(), max_px: int = 120) -> np.ndarray:
    """A small spot inside the drawing with a green cast from the screen (green at least red, well above blue) is recoloured with
    the median of the drawing around it; no character colour is green, and the outer outline is never touched.
    khaki_boxes: [x0, y0, x1, y1] boxes (baked pixels, recorded per figure in sheets.json "touchups") where a pale-yellow strip the
    model PAINTED into a gap (R1 laugh, between hand and trousers) is recoloured the same way. Only inside a recorded box: the
    prof's own trouser and shoe highlights have the same colour."""
    a = t.astype(int)
    r, g, b, top = a[..., 0], a[..., 1], a[..., 2], a[..., :3].max(-1)
    cast = (g >= r - 3) & (g - b > 25) & (top <= 190)
    for x0, y0, x1, y1 in khaki_boxes:
        box = np.zeros(cast.shape, bool)
        box[y0:y1, x0:x1] = True
        cast |= box & (g - b > 40)                       # yellow or khaki: the box itself says where
    cast &= (a[..., 3] > 100) & (top > 60)
    near_edge = a[..., 3] < 100                          # never the outer outline (its edge pixels blend into nothing)
    for _ in range(2):
        e = near_edge.copy()
        e[1:] |= near_edge[:-1]; e[:-1] |= near_edge[1:]; e[:, 1:] |= near_edge[:, :-1]; e[:, :-1] |= near_edge[:, 1:]
        near_edge = e
    lab, n = label(cast)
    if n == 0:
        return t
    area = np.bincount(lab.ravel())
    t = t.copy()
    for i in np.flatnonzero((area <= max_px) & (area > 0)):
        if i == 0:
            continue
        ys, xs = np.nonzero(lab == i)
        if near_edge[ys, xs].any():
            continue
        y0, y1, x0, x1 = max(0, ys.min() - 3), ys.max() + 4, max(0, xs.min() - 3), xs.max() + 4
        box = t[y0:y1, x0:x1]
        ring = (box[..., 3] > 200) & ~cast[y0:y1, x0:x1]
        if ring.sum() >= 4:
            box[lab[y0:y1, x0:x1] == i, :3] = np.median(box[ring][:, :3], axis=0).astype(t.dtype)
    return t


def hair_gaps_to_hair(t: np.ndarray, filled: np.ndarray, max_px: int = HAIR_GAP) -> np.ndarray:
    """polish() closes tiny gaps opaque in outline ink (right for the sliver between Marie's glasses arm and cheek). A gap between
    strands of white hair, open to the outside by a thin channel in the sheet (P05 behind_back), then shows as a black blob in
    the hair: a filled gap surrounded by light grey/white is given the hair colour instead."""
    lab, n = label(filled)
    if n == 0:
        return t
    area = np.bincount(lab.ravel())
    t = t.copy()
    for i in range(1, n + 1):
        if area[i] > max_px:
            continue
        ys, xs = np.nonzero(lab == i)
        y0, y1, x0, x1 = max(0, ys.min() - 3), ys.max() + 4, max(0, xs.min() - 3), xs.max() + 4
        box = t[y0:y1, x0:x1]
        ring = (box[..., 3] >= 250) & (lab[y0:y1, x0:x1] != i) & (box[..., :3].max(axis=2) > 140)
        if ring.sum() < 6:
            continue
        med = np.median(box[ring][:, :3].astype(int), axis=0)
        if med.min() > 170 and med.max() - med.min() < 40 and ring.mean() > 0.5:
            box[lab[y0:y1, x0:x1] == i, :3] = med.astype(t.dtype)
    return t


def fill_pinholes(t: np.ndarray, max_px: int = 40, tinted_px: int = 2000) -> np.ndarray:
    """A few half-keyed pixels inside the drawing (a green-tinted JPEG pixel in Marie's hair, M14 yawn) are a pinhole the bake
    re-inks into a dark square. A see-through patch of at most max_px pixels, closed in on every side by solid drawing, is
    filled with the colour around it. Real gaps (between an arm and the body) are far bigger and stay open.
    A bigger hole (up to tinted_px) is filled too when it was a green-TINTED part of the drawing, not the green screen: the key
    leaves screen green dark (about 42,46,20) and a tinted streak of white hair light (189,197,192; the prof's hair, P05).
    Real small holes (the loops of a phone cord) show the screen and stay open."""
    holes = t[..., 3] < 250
    lab, n = label(holes)
    if n < 2:
        return t
    area = np.bincount(lab.ravel())
    edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])))
    t = t.copy()
    for i in np.flatnonzero((area <= tinted_px) & (area > 0)):
        if i == 0 or i in edge:
            continue
        ys, xs = np.nonzero(lab == i)
        y0, y1, x0, x1 = max(0, ys.min() - 2), ys.max() + 3, max(0, xs.min() - 2), xs.max() + 3
        box = t[y0:y1, x0:x1]
        ring = box[..., 3] >= 250
        if not ring.any():
            continue
        if area[i] > max_px and np.median(t[..., :3][lab == i].max(axis=1)) < 120:   # the screen itself shows through
            med = np.median(box[ring][:, :3].astype(int), axis=0)
            in_hair = area[i] <= HAIR_GAP and med.min() > 170 and med.max() - med.min() < 40
            if not in_hair:
                continue                          # a real hole (a phone cord loop, a mug handle) stays open
        box[lab[y0:y1, x0:x1] == i] = np.append(np.median(box[ring][:, :3], axis=0), 255).astype(t.dtype)
    return t


def split(img: Image.Image, n: int, min_part: int = 40, keep_loose: bool = False) -> list[np.ndarray]:
    """The n figures of a sheet as RGBA crops, left to right. Figures may overlap in x (an arm over the next figure's hair): each is
    its own connected shape. Loose bits (words the model wrote, motion lines, specks) are dropped; with keep_loose (a chalk-dust
    puff, bubbles) they join the nearest figure."""
    from production import identity
    a = np.array(identity.key_green(img.convert("RGB")))
    lab, k = label(a[..., 3] > 40)
    if k == 0:
        return []
    area = np.bincount(lab.ravel(), minlength=k + 1)
    area[0] = 0
    seeds = [int(i) for i in np.argsort(area)[::-1][:n] if area[i] > 0]
    boxes = {}
    for i in range(1, k + 1):
        if i not in seeds and (area[i] < min_part or not keep_loose):
            continue
        ys, xs = np.nonzero(lab == i)
        boxes[i] = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    owner = {s: s for s in seeds}
    for i, (x0, y0, x1, y1) in boxes.items():
        if i in owner:
            continue
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2

        def dist(s):
            X0, Y0, X1, Y1 = boxes[s]
            return max(X0 - cx, 0, cx - X1) + max(Y0 - cy, 0, cy - Y1)
        owner[i] = min(seeds, key=dist)
    out = []
    for s in sorted(seeds, key=lambda s: (boxes[s][0] + boxes[s][2]) / 2):
        mine = [i for i, o in owner.items() if o == s]
        m = np.isin(lab, mine)
        ys, xs = np.nonzero(m)
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        t = a[y0:y1, x0:x1].copy()
        t[..., 3] = np.where(m[y0:y1, x0:x1], t[..., 3], 0)
        out.append(np.pad(t, ((12, 12), (12, 12), (0, 0))))
    return out


SAME_OUTLINE = 0.93                    # two frames of one animation closer than this are copies


def same_outline(a: np.ndarray, b: np.ndarray) -> float:
    """How alike two cut figures' outlines are (IoU of the silhouettes at one small size)."""
    sa, sb = (np.asarray(Image.fromarray(((c[..., 3] > 100) * 255).astype("uint8")).resize((96, 192))) > 127 for c in (a, b))
    return float((sa & sb).sum() / max(1, (sa | sb).sum()))


def inspect(sid: str, path: Path | None = None) -> dict:
    """What the human's sheet really contains: size, figures found and their heights, how clean the green is."""
    cat = load()
    s = sheet(sid, cat)
    path = path or _inbox(s)
    img = Image.open(path).convert("RGB")
    want = len(s["frames"])
    figs = split(img, want + 2, keep_loose=bool(s.get("keep_loose")))   # look for extras too
    big = [f for f in figs if f.shape[0] > 0.5 * max(g.shape[0] for g in figs)]
    rgb = np.asarray(img).astype(int)
    green = (rgb[..., 1] > 200) & (rgb[..., 0] < 90) & (rgb[..., 2] < 90)
    problems = []
    if len(big) != want:
        problems.append(f"found {len(big)} figures, the sheet needs {want}")
    elif s.get("keep_loose"):                                       # the extra seeds took the loose bits (sparkles, bubbles): cut
        big = split(img, want, keep_loose=True)                     # again exactly as the import does, so the preview shows them
    hs = [f.shape[0] - 24 for f in big]
    need = cat["format"]["min_figure_px"]
    if s["char"] != "props":                                        # sharp = at least the size the character is stored at
        from production.assets import importer
        need = min(need, int(importer.ref_height(s["char"]) * 0.95))
    if hs and sorted(hs)[len(hs) // 2] < need:
        problems.append(f"figures about {sorted(hs)[len(hs) // 2]} px tall: under {need} px (pick 2K or 4K)")
    if (s.get("sequence") or s.get("batch")) and len(big) == want:   # an animation needs every frame to differ: also 1 vs 3 of a
        org = s.get("origin", {})                                     # walk, which must swap legs and arms (M06 drew 1 = 3 three times)
        anim = {sid for sid in org.values() if sheet(sid, cat).get("sequence")}
        for i in range(want):
            for j in range(i + 1, want):
                if s.get("batch") and not (org[s["frames"][i][0]] == org[s["frames"][j][0]] in anim):
                    continue                                          # on a combined sheet: only frames of the same animation
                iou = same_outline(big[i], big[j])
                if iou > SAME_OUTLINE:
                    problems.append(f"figures {i + 1} and {j + 1} have almost the same outline ({iou:.2f}): the animation would stall")
    edge = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    if ((edge[:, 1] < 200) | (edge[:, 0] > 90)).mean() > 0.02:
        problems.append("something touches the picture edge (cut off?)")
    return {"sheet": sid, "size": img.size, "figures": len(big), "want": want, "heights": hs,
            "green_share": round(float(green.mean()), 2), "problems": problems, "crops": big}


def preview(sid: str, out: Path | None = None, path: Path | None = None) -> Path:
    """The cut figures side by side on grey with their ids under them: what the human approves."""
    from PIL import ImageDraw
    cat = load()
    s = sheet(sid, cat)
    info = inspect(sid, path)
    crops = info["crops"]
    h = 700
    tiles = []
    for c in crops:
        im = Image.fromarray(c, "RGBA")
        im = im.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS)
        tiles.append(im)
    W = sum(t.width for t in tiles) + 40 * (len(tiles) + 1)
    bg = Image.new("RGB", (W, h + 90), (70, 74, 80))
    d = ImageDraw.Draw(bg)
    x = 40
    for i, t in enumerate(tiles):
        bg.paste(t, (x, 20), t)
        name = s["frames"][i][0] if i < len(s["frames"]) else "EXTRA"
        d.text((x + t.width // 2 - 30, h + 40), f"{i + 1} {name}", fill=(255, 255, 255))
        x += t.width + 40
    out = out or S.WORK / "assets_tmp" / (f"sheet_{sid}.png" if path is None else f"sheet_{sid}_{Path(path).stem}.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    bg.save(out)
    return out


def import_sheet(sid: str, log=print, path: Path | None = None, only: list[str] | None = None,
                 pick: dict[str, int] | None = None, flip: set[str] | frozenset = frozenset()) -> list[Path]:
    """Cut the human's sheet into its figures and bake each into the library (assets/rig/<char>/<figure id>.png): key, despill,
    re-ink, ONE scale for the whole sheet (the median figure height -> the character's stored height; a sheet drawn too small is
    enlarged with Real-ESRGAN on its green first), feet found for the baseline. Not approved until the human says so.
    path: another take of the sheet (default the inbox file); only: import just these figure ids from it (a redo where one figure
    came out right and another went wrong: the good figures of both takes are kept). pick: {figure id: shape number, left to
    right from 1} when figures touched and fused into fewer shapes (P03): only the named figures, each from its own shape.
    flip: figure ids mirrored left-right before baking (the human agreed 2026-12-07): a figure that came out right but facing the
    wrong way (R3 bow_2), or a pose made from another's mirror image (R5: dance_2 = dance_1 mirrored, with --pick). Both
    characters are symmetric (centred bow tie, buttons, pendant), so a mirrored drawing is still on model."""
    from production import identity, teacher2
    from production.assets import catalog, importer
    cat = load()
    s = sheet(sid, cat)
    if s["char"] == "props":
        raise NotImplementedError("prop sheets are imported with the prop library (not built yet)")
    src = Path(path) if path else _inbox(s)
    img = Image.open(src).convert("RGB")
    n = len(s["frames"])
    ids = [fid for fid, _ in s["frames"]]
    if only and set(only) - set(ids):
        raise ValueError(f"{sid}: no figure {sorted(set(only) - set(ids))} (has {ids})")
    if set(flip) - set(ids):
        raise ValueError(f"{sid}: cannot flip {sorted(set(flip) - set(ids))} (has {ids})")
    if pick and set(pick) - set(ids):
        raise ValueError(f"{sid}: no figure {sorted(set(pick) - set(ids))} (has {ids})")
    crops = split(img, n, keep_loose=bool(s.get("keep_loose")))
    if pick:                                                         # fused figures: the shapes found, left to right
        crops = split(img, n + 2, keep_loose=bool(s.get("keep_loose")))
        crops = [c for c in crops if c.shape[0] > 0.5 * max(x.shape[0] for x in crops)]
        if max(pick.values()) > len(crops) or min(pick.values()) < 1:
            raise ValueError(f"{sid}: {len(crops)} shapes found, cannot pick {pick}")
        only = list(pick)
    elif len(crops) != n:
        raise RuntimeError(f"{sid}: found {len(crops)} figures, expected {n}")
    hs = sorted(importer.bbox(c)[3] - importer.bbox(c)[1] for c in ([crops[v - 1] for v in pick.values()] if pick else crops))
    k = importer.ref_height(s["char"]) / hs[len(hs) // 2]
    if k > 1.15:                                                     # too small: enlarge the whole sheet on its green, then cut again
        rgb = np.dstack([np.asarray(img), np.full(img.size[::-1], 255, "uint8")])
        img = Image.fromarray(identity.upscale(rgb)[..., :3], "RGB")
        crops, k = split(img, n, keep_loose=bool(s.get("keep_loose"))), k / identity.SCALE
        if pick:
            crops = split(img, n + 2, keep_loose=bool(s.get("keep_loose")))
            crops = [c for c in crops if c.shape[0] > 0.5 * max(x.shape[0] for x in crops)]
    raw = importer.keep_raw(s["char"], f"sheet_{sid}" + ("" if src.stem == sid else f"_{src.stem}"), src,
                            {"provider": "nano_banana", "sheet": sid})
    catalog.load.cache_clear()
    out = []
    pairs = [(ids.index(f), (f, None), crops[pick[f] - 1]) for f in pick] if pick else         [(i, fr, t) for i, (fr, t) in enumerate(zip(s["frames"], crops))]
    for i, (fid, _), t in pairs:
        if only and fid not in only:
            continue
        if fid in flip:
            t = np.ascontiguousarray(t[:, ::-1])
        out.append(_bake(s, fid, t, k, {"provider": "nano_banana", "sheet": s.get("origin", {}).get(fid, sid), "figure": i + 1,
                                        "sequence": bool(s.get("sequence")), **({"redo": sid} if s.get("batch") else {}),
                                        **({"flipped": True} if fid in flip else {})}, raw, log))
        if s.get("batch"):
            _mark_made(s, fid, src)
    return out


def _bake(s: dict, fid: str, t: np.ndarray, k: float, source: dict, raw, log=print) -> Path:
    """One cut figure into the library: despill, scale by k, re-ink, clean leftover green, save."""
    from production import identity, teacher2
    from production.assets import importer
    # keep_loose: the cut already chose the loose bits that belong to the figure (bubbles over a flask, M12); keep_figure would drop them
    t = fill_pinholes(t)
    big = importer.despill_edge(t if s.get("keep_loose") else importer.keep_figure(t))
    big = identity._premul_resize(big, (max(1, round(big.shape[1] * k)), max(1, round(big.shape[0] * k))))
    clear = big[..., 3] < 20
    big = importer.despill_edge(np.array(teacher2.polish(Image.fromarray(importer.ink_clear(big), "RGBA"),
                                                         blur=max(1.1, importer.EDGE_BLUR * k))))
    big = green_cast_spots(hair_gaps_to_hair(big, clear & (big[..., 3] >= 200)),
                           khaki_boxes=load().get("touchups", {}).get(f"{s['char']}/{fid}", []))
    if s["char"] in OLIVE_TO_INK:
        big = olive_to_ink(big)
    p = importer.save_still(s["char"], fid, big, source, raw, scaled=True)
    log(f"  {s['char']}/{fid}: {big.shape[1]}x{big.shape[0]}")
    return p
