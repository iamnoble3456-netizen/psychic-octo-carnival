"""Freesound SFX/BGM fetcher. Only CC0 and CC-BY (no NC/ND). Uses HQ preview mp3 (no OAuth needed)."""
import json

import requests

from config import settings as S
from ingestion.common import UA, download, slug

AUDIO_DIR = S.WORK / "audio"
INDEX = AUDIO_DIR / "index.json"


def _load():
    return json.loads(INDEX.read_text(encoding="utf-8")) if INDEX.exists() else []


def fetch(query: str, kind: str = "sfx", n: int = 3):
    k = S.key("freesound")
    if not k:
        raise SystemExit("FREESOUND_API_KEY not set")
    dur = "duration:[0.3 TO 6]" if kind == "sfx" else "duration:[60 TO 150]"
    lic = 'license:("Creative Commons 0" OR "Attribution")'
    r = requests.get("https://freesound.org/apiv2/search/text/", headers=UA, timeout=30, params={
        "query": query, "filter": f"{dur} {lic}", "fields": "id,name,username,license,url,duration,previews",
        "page_size": n, "token": k})
    r.raise_for_status()
    idx = _load()
    have = {i["id"] for i in idx}
    out = []
    for s in r.json().get("results", []):
        if s["id"] in have:
            continue
        link = s["previews"].get("preview-hq-mp3")
        if not link:
            continue
        path = AUDIO_DIR / kind / f"{slug(s['name'])}-{s['id']}.mp3"
        try:
            tmp = path.with_suffix(".part")
            download(link, tmp)
            tmp.replace(path)
        except Exception as e:  # flaky connection: skip this track, never keep partial files
            print("skip", s["id"], e)
            path.with_suffix(".part").unlink(missing_ok=True)
            continue
        cc0 = "zero" in s["license"] or "0" in s["license"].split("/")[-2:]
        rec = {"id": s["id"], "kind": kind, "path": str(path), "name": s["name"], "creator": s["username"],
               "license": "cc0" if cc0 else "cc-by", "duration": s["duration"], "url": s["url"],
               "attribution": f"\"{s['name']}\" by {s['username']} (Freesound, {s['license']}) {s['url']}"}
        idx.append(rec)
        out.append(rec)
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps(idx, indent=2), encoding="utf-8")
    return out
