"""Character asset library: catalog (what exists and what it is for), providers (who can make it), importer (bake it for good).

Commands (cli.py assets ...):
  status [char]            coverage per character: have / falls back to / approved
  check                    catalog sanity (ids, fallbacks, loops)
  providers                which providers can run here and why not
  motion <id>              make the local reference motion clip for an action (WanGP text-to-video)
  make <char> <id> [--provider p]   make + import one item with the first provider that can
  import                   bake everything waiting in assets/inbox/
  derive <char>            cut stills whose catalog entry says make.action from baked action clips
  approve <char> <id>...   mark items approved after the human has seen the contact sheet
  sheet <char>             contact sheet of every baked item -> work/assets_tmp/sheet_<char>.png
"""
from pathlib import Path

from production.assets import catalog, importer, providers, refs


def make(char: str, item_id: str, provider: str | None = None, log=print) -> Path:
    it = catalog.items(char)[item_id]
    if it["kind"] == "mouth":
        raise ValueError("mouths come from the character's mouth chart, not from a provider")
    if (it.get("make") or {}).get("from") == "sheet" and provider is None:
        raise ValueError(f"{item_id} comes from the character sheet; pass --provider to remake it anyway")
    if (it.get("make") or {}).get("action") and provider is None:
        return importer.still_from_action(char, item_id)
    mods = [providers.get(provider)] if provider else providers.first_available(it["kind"])
    for m in mods:
        ok, why = m.available()
        if not ok:
            log(f"  {m.NAME}: {why}")
            continue
        res = m.make(char, it, refs.TMP / "made")
        if res:
            log(f"  {m.NAME}: {res['file']}")
            return importer.import_any(char, item_id, res["file"], res["source"])
        log(f"  {m.NAME}: nothing for {char}/{item_id}")
    raise RuntimeError(f"no provider could make {char}/{item_id}")


def import_inbox(log=print) -> list[Path]:
    from production.assets.providers import inbox
    done = []
    for char, iid, f in inbox.pending():
        try:
            res = inbox.make(char, {"id": iid}, refs.TMP)
            p = importer.import_any(char, iid, res["file"], res["source"])
            f.unlink()
            side = f.with_suffix(".json")
            if side.exists():
                side.unlink()
            done.append(p)
            log(f"  {char}/{iid} -> {p}")
        except Exception as e:                      # one bad drop must not block the rest; it stays in the inbox
            log(f"  {char}/{iid}: {e}")
    return done


def derive(char: str, log=print) -> list[Path]:
    out = []
    for iid, it in catalog.items(char).items():
        act = (it.get("make") or {}).get("action")
        if it["kind"] == "still" and act and catalog.path(char, act) is not None:
            out.append(importer.still_from_action(char, iid))
            log(f"  {char}/{iid} <- {act}")
    return out


def sheet(char: str, cell: int = 220) -> Path:
    """Contact sheet: every item that has its own file, labelled, on a checker so the cut edge shows."""
    from PIL import Image, ImageDraw
    rows = [r for r in catalog.status(char) if r["have"]]
    cols = 8
    W, H = cols * cell, max(1, -(-len(rows) // cols)) * (cell + 24)
    can = Image.new("RGB", (W, H), (236, 236, 236))
    d = ImageDraw.Draw(can)
    for k, r in enumerate(rows):
        x, y = (k % cols) * cell, (k // cols) * (cell + 24)
        for i in range(0, cell, 16):
            for j in range(0, cell, 16):
                if (i // 16 + j // 16) % 2:
                    d.rectangle((x + i, y + j, x + i + 15, y + j + 15), fill=(214, 214, 214))
        p = catalog.path(char, r["id"])
        if r["kind"] == "action":
            fr, _ = importer.load_action(p)
            im = fr[len(fr) // 2]
        else:
            im = Image.open(p).convert("RGBA")
        im.thumbnail((cell - 8, cell - 8), Image.LANCZOS)
        can.paste(im, (x + (cell - im.width) // 2, y + cell - im.height - 4), im)
        d.text((x + 4, y + cell + 4), f"{r['id']}{' *' if r['approved'] else ''}" + (" [act]" if r["kind"] == "action" else ""),
               fill=(20, 20, 20))
    refs.TMP.mkdir(parents=True, exist_ok=True)
    f = refs.TMP / f"sheet_{char}.png"
    can.save(f)
    return f
