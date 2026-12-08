"""Inbox provider: a file someone dropped into assets/inbox/<char>/<id>.<ext>.

This is how anything outside the app feeds the library: Claude running the Viggle MCP, the human making a picture in Nano Banana or any
other tool, a free API used by hand. An optional <id>.json next to the file says where it came from (copied into the item's meta).
"""
import json
from pathlib import Path

from config import settings as S
from production.assets import importer

NAME = "inbox"
INBOX = S.ROOT / "assets" / "inbox"
EXTS = (".mp4", ".webm", ".mov", ".png", ".webp", ".jpg", ".jpeg")


def available() -> tuple[bool, str]:
    return True, f"drop files in {importer.rel(INBOX)}/<char>/<id>.<ext>"


def find(char: str, item_id: str) -> Path | None:
    for ext in EXTS:
        f = INBOX / char / f"{item_id}{ext}"
        if f.exists():
            return f
    return None


def make(char: str, item: dict, out_dir: Path) -> dict | None:
    f = find(char, item["id"])
    if f is None:
        return None
    side = f.with_suffix(".json")
    src = json.loads(side.read_text(encoding="utf-8")) if side.exists() else {}
    return {"file": f, "source": {"provider": NAME, **src}}


def pending() -> list[tuple[str, str, Path]]:
    """(char, id, file) for everything waiting in the inbox."""
    out = []
    if INBOX.exists():
        for d in sorted(p for p in INBOX.iterdir() if p.is_dir()):
            for f in sorted(d.iterdir()):
                if f.suffix.lower() in EXTS:
                    out.append((d.name, f.stem, f))
    return out
