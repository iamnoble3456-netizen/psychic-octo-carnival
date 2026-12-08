"""Viggle REST API (Video Remix, https://docs.viggle.ai): the character picture + a motion -> a clip on solid green.

Runs only when VIGGLE_API_KEY is set (the human sets it; it is never written to the repo). Cost is about 1 credit ($0.01) per
character-second. Viggle deletes results 24 h after they finish, so the clip is downloaded at once and kept in assets/raw/.
Motion: an official template (catalog `make.viggle_template`, imported once into the account) or the item's local reference clip
(assets/raw/motion/<id>.mp4, dropped in by the human) uploaded as `motion_video`.
"""
import json
import time
from pathlib import Path

import requests

from config import settings as S
from production.assets import importer, refs

NAME = "viggle_api"
BASE = "https://apis.viggle.ai/v1"
GREEN = "0,255,0"
POLL_S = 5
WAIT_S = 20 * 60
IMPORTED = S.WORK / "viggle_motions.json"        # template id -> motion asset id in the account (local cache, not secret)


def _key() -> str | None:
    return S.key("viggle")


def available() -> tuple[bool, str]:
    return (True, "VIGGLE_API_KEY set") if _key() else (False, "VIGGLE_API_KEY not set")


def _h() -> dict:
    return {"Authorization": f"Bearer {_key()}"}


def _motion_id(template: str) -> str:
    cache = json.loads(IMPORTED.read_text(encoding="utf-8")) if IMPORTED.exists() else {}
    if template not in cache:
        r = requests.post(f"{BASE}/motions/import", headers=_h(), json={"template_id": template}, timeout=60)
        r.raise_for_status()
        body = r.json()
        cache[template] = body.get("id") or body.get("asset_id") or (body.get("data") or {}).get("id")
        IMPORTED.parent.mkdir(parents=True, exist_ok=True)
        IMPORTED.write_text(json.dumps(cache, indent=1), encoding="utf-8")
    return cache[template]


def make(char: str, item: dict, out_dir: Path) -> dict | None:
    tpl = (item.get("make") or {}).get("viggle_template")
    clip = None if tpl else refs.motion_clip(item["id"])
    if not tpl and clip is None:
        return None                                       # no motion source for this item
    ref = refs.ref_image(char)
    data = {"background_mode": "solid", "bg_color": GREEN}
    files = {"image": (ref.name, ref.read_bytes(), "image/png")}
    if tpl:
        data["motion_id"] = _motion_id(tpl)
    else:
        files["motion_video"] = (clip.name, clip.read_bytes(), "video/mp4")
    key = f"stopscroll-{char}-{item['id']}-{tpl or clip.stat().st_size}"
    r = requests.post(f"{BASE}/renders", headers={**_h(), "Idempotency-Key": key}, data=data, files=files, timeout=600)
    r.raise_for_status()
    rid = r.json()["id"]
    url = _wait(rid)
    out_dir.mkdir(parents=True, exist_ok=True)
    f = out_dir / f"{char}_{item['id']}.mp4"
    with requests.get(url, stream=True, timeout=300) as dl:
        dl.raise_for_status()
        with open(f, "wb") as fh:
            for chunk in dl.iter_content(1 << 20):
                fh.write(chunk)
    return {"file": f, "source": {"provider": NAME, "render_id": rid, "motion_template": tpl,
                                  "motion": importer.rel(clip) if clip else None}}


def _wait(rid: str) -> str:
    t0 = time.time()
    while time.time() - t0 < WAIT_S:
        r = requests.get(f"{BASE}/videos/{rid}", headers=_h(), timeout=60)
        r.raise_for_status()
        b = r.json()
        if b.get("status") == "ready" and b.get("video_url"):
            return b["video_url"]
        if b.get("status") in ("failed", "cancelled"):
            raise RuntimeError(f"Viggle render {rid} {b.get('status')}: {b.get('error')}")
        time.sleep(POLL_S)
    raise TimeoutError(f"Viggle render {rid} not ready after {WAIT_S}s")
