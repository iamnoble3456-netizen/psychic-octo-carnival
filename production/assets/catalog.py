"""The pose / action / mouth catalog (config/pose_catalog.json): what every character can do and where its picture lives.

Render-time code asks only for catalog ids. resolve() turns an id into a local file, walking the item's `fallback` chain until a
file exists, so a missing asset degrades to a near pose instead of failing the build. Nothing here reaches the network.

Where files live (all inside the repo, kept for good):
  stills / mouths: assets/rig/<char>/<id>.png       (prof also falls back to his original sheet rig, assets/teacher2/<id>.png)
  actions:         assets/actions/<char>/<id>/      (0000.png, 0001.png, ... + meta.json)
"""
import json
from functools import lru_cache
from pathlib import Path

from config import settings as S

CATALOG = S.ROOT / "config" / "pose_catalog.json"
RIG = S.ROOT / "assets" / "rig"
ACTIONS = S.ROOT / "assets" / "actions"
KINDS = ("still", "action", "mouth")
# which kinds an item may fall back to: a missing action can be shown as a still slid across the stage, never the other way
FALLS_TO = {"still": {"still"}, "mouth": {"mouth"}, "action": {"action", "still"}}


SHEETS = S.ROOT / "config" / "sheets.json"


@lru_cache(maxsize=1)
def load(path: Path = CATALOG) -> dict:
    """The catalog, plus one still item for every figure of the human's Nano Banana sheets (config/sheets.json) that the catalog does
    not list yet (falls back to `idle`), so every sheet figure has an id scripts can ask for."""
    cat = json.loads(Path(path).read_text(encoding="utf-8"))
    if path == CATALOG and SHEETS.exists():
        have = {it["id"]: it for it in cat["items"]}
        new: dict[str, dict] = {}
        for sh in json.loads(SHEETS.read_text(encoding="utf-8"))["sheets"]:
            if sh["char"] not in cat["characters"]:
                continue
            for fid, _ in sh["frames"] + sh.get("kept", []):                # kept = good poses from an earlier take of this sheet
                it = have.get(fid)
                if it is not None and sh["char"] in it.get("chars", cat["characters"]):
                    continue
                if it is not None:                                       # same id, other character only: widen it
                    it["chars"] = sorted(set(it.get("chars", [])) | {sh["char"]})
                    continue
                g = new.setdefault(fid, {"id": fid, "kind": "still", "uses": [], "fallback": "idle", "chars": [],
                                         "make": {"from": "nb_sheet", "sheet": sh["id"]}})
                g["chars"] = sorted(set(g["chars"]) | {sh["char"]})
        cat["items"] += list(new.values())
    return cat


def chars(cat: dict | None = None) -> list[str]:
    return list((cat or load())["characters"])


def items(char: str, cat: dict | None = None) -> dict[str, dict]:
    """id -> item for one character (items without `chars` belong to every character)."""
    cat = cat or load()
    if char not in cat["characters"]:
        raise KeyError(f"unknown character {char!r}")
    return {it["id"]: it for it in cat["items"] if char in it.get("chars", cat["characters"])}


def path(char: str, item_id: str, cat: dict | None = None) -> Path | None:
    """The item's own file or folder if it exists on disk, else None (no fallback)."""
    cat = cat or load()
    it = items(char, cat).get(item_id)
    if it is None:
        return None
    if it["kind"] == "action":
        d = ACTIONS / char / item_id
        return d if (d / "meta.json").exists() else None
    for base in (RIG / char, _legacy(char, cat)):
        if base and (base / f"{item_id}.png").exists():
            return base / f"{item_id}.png"
    return None


def _legacy(char: str, cat: dict) -> Path | None:
    d = cat["characters"][char].get("legacy_dir")
    return S.ROOT / d if d else None


def resolve(char: str, item_id: str, cat: dict | None = None) -> tuple[str, Path]:
    """(the id actually used, its path). Unknown ids raise KeyError; a chain with nothing on disk raises FileNotFoundError."""
    cat = cat or load()
    its = items(char, cat)
    if item_id not in its:
        raise KeyError(f"{char}: {item_id!r} is not in the pose catalog")
    seen, cur = [], item_id
    while cur is not None:
        if cur in seen:
            raise ValueError(f"{char}: fallback loop {' -> '.join(seen + [cur])}")
        seen.append(cur)
        p = path(char, cur, cat)
        if p is not None:
            return cur, p
        cur = its[cur].get("fallback")
    raise FileNotFoundError(f"{char}: nothing on disk for {' -> '.join(seen)}")


def status(char: str, cat: dict | None = None) -> list[dict]:
    """One row per item: own file present?, what it resolves to now, and whether it has been approved."""
    cat = cat or load()
    rows = []
    for iid, it in items(char, cat).items():
        own = path(char, iid, cat)
        try:
            used = resolve(char, iid, cat)[0]
        except (FileNotFoundError, ValueError):
            used = None
        rows.append({"id": iid, "kind": it["kind"], "have": own is not None, "uses": used,
                     "approved": bool(own and _meta(own).get("approved"))})
    return rows


def _meta(p: Path) -> dict:
    m = (p / "meta.json") if p.is_dir() else p.with_suffix(".json")
    return json.loads(m.read_text(encoding="utf-8")) if m.exists() else {}


def problems(cat: dict | None = None) -> list[str]:
    """Static checks of the catalog itself (no disk): ids, kinds, fallbacks, loops, roots, uses."""
    cat = cat or load()
    out, ids = [], [it["id"] for it in cat["items"]]
    for d in {i for i in ids if ids.count(i) > 1}:
        out.append(f"duplicate id {d}")
    for root in cat.get("roots", []):
        it = next((x for x in cat["items"] if x["id"] == root), None)
        if it is None or it.get("fallback") is not None or it.get("chars"):
            out.append(f"root {root} must exist for every character with no fallback")
    for ch in cat["characters"]:
        its = items(ch, cat)
        for iid, it in its.items():
            if it["kind"] not in KINDS:
                out.append(f"{ch}/{iid}: kind {it['kind']!r}")
            for u in it.get("uses", []):
                if u not in cat.get("uses", {}):
                    out.append(f"{ch}/{iid}: unknown use {u!r}")
            fb = it.get("fallback")
            if fb is None:
                if iid not in cat.get("roots", []):
                    out.append(f"{ch}/{iid}: no fallback but not a root")
                continue
            if fb not in its:
                out.append(f"{ch}/{iid}: fallback {fb!r} missing for this character")
                continue
            if its[fb]["kind"] not in FALLS_TO[it["kind"]]:
                out.append(f"{ch}/{iid}: {it['kind']} cannot fall back to {its[fb]['kind']} {fb}")
            seen, cur = [iid], fb                                   # every chain must end at a root, without loops
            while cur is not None and cur not in seen:
                seen.append(cur)
                cur = its.get(cur, {}).get("fallback")
            if cur is not None:
                out.append(f"{ch}/{iid}: fallback loop {' -> '.join(seen + [cur])}")
            elif seen[-1] not in cat.get("roots", []):
                out.append(f"{ch}/{iid}: chain ends at {seen[-1]}, not a root")
            src = (it.get("make") or {}).get("action")
            if src and (src not in its or its[src]["kind"] != "action"):
                out.append(f"{ch}/{iid}: made from unknown action {src!r}")
    return out


def check_ids(char: str, wanted: list[str], cat: dict | None = None) -> list[str]:
    """For script validators: every id a script asks for must be in the catalog for that character."""
    its = items(char, cat)
    return [f"{char}: {w!r} is not in the pose catalog" for w in wanted if w not in its]

