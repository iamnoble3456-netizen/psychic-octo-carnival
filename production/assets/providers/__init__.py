"""Asset providers: anything that can turn a catalog item into a raw green-screen picture or clip.

Every provider module has:
  NAME: str
  available() -> tuple[bool, str]          (False + the reason when it cannot run here: no key, app not installed, ...)
  make(char, item, out_dir) -> dict | None (writes a raw file into out_dir; returns {"file": Path, "source": {...}} or None)

They run only when the human asks for new assets (`cli.py assets make`), never while a video is built. Order and on/off live in
config/asset_providers.json; free ones go first. A new API is one more module here plus one line in that file.
"""
import importlib
import json

from config import settings as S

CONFIG = S.ROOT / "config" / "asset_providers.json"


def configured() -> list[dict]:
    return json.loads(CONFIG.read_text(encoding="utf-8"))["providers"]


def get(name: str):
    return importlib.import_module(f"production.assets.providers.{name}")


def report() -> list[tuple[str, bool, str]]:
    out = []
    for p in configured():
        if not p.get("enabled", True):
            out.append((p["name"], False, "disabled in config/asset_providers.json"))
            continue
        try:
            ok, why = get(p["name"]).available()
        except Exception as e:                          # a broken provider must not stop the others
            ok, why = False, f"error: {e}"
        out.append((p["name"], ok, why))
    return out


def first_available(kind: str) -> list:
    """Providers that can run now and make this kind of item, in configured order."""
    mods = []
    for p in configured():
        if p.get("enabled", True) and kind in p.get("kinds", ["still", "action"]):
            m = get(p["name"])
            if m.available()[0]:
                mods.append(m)
    return mods
