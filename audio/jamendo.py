"""Jamendo music fetcher. License policy: ONLY CC-BY and CC0/public-domain (no NC, ND, or SA).
Instrumental, tag-filtered; attribution saved in the shared audio index (same as Freesound)."""
import json
import re

import requests

from config import settings as S
from ingestion.common import UA, download, slug

AUDIO_DIR = S.WORK / "audio"
INDEX = AUDIO_DIR / "index.json"
API = "https://api.jamendo.com/v3.0/tracks/"


def _license_ok(url: str) -> str | None:
    """Return 'cc-by' / 'cc0' for allowed licenses, else None."""
    u = (url or "").lower()
    if "publicdomain/zero" in u:
        return "cc0"
    m = re.search(r"creativecommons\.org/licenses/([a-z\-]+)/", u)
    return "cc-by" if m and m.group(1) == "by" else None  # rejects by-nc, by-nd, by-sa, by-nc-sa ...


def fetch(tags: str = "funny", n: int = 5, min_sec: int = 60, max_sec: int = 240, scan: int = 200):
    cid = S.key("jamendo")
    if not cid:
        raise SystemExit("JAMENDO_CLIENT_ID not set")
    r = requests.get(API, headers=UA, timeout=30, params={
        "client_id": cid, "format": "json", "limit": scan, "tags": tags, "vocalinstrumental": "instrumental",
        "include": "licenses+musicinfo", "audioformat": "mp32", "order": "popularity_total", "durationbetween": f"{min_sec}_{max_sec}"})
    r.raise_for_status()
    idx = json.loads(INDEX.read_text(encoding="utf-8")) if INDEX.exists() else []
    have = {i["id"] for i in idx}
    out = []
    for t in r.json().get("results", []):
        lic = _license_ok(t.get("license_ccurl"))
        tid = f"jamendo-{t['id']}"
        if not lic or tid in have:
            continue
        link = t.get("audiodownload") if t.get("audiodownload_allowed", True) else t.get("audio")
        link = link or t.get("audio")
        path = AUDIO_DIR / "bgm" / f"{slug(t['name'])}-{tid}.mp3"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".part")
            download(link, tmp)
            tmp.replace(path)
        except Exception as e:  # flaky connection: skip, never keep partial files
            print("skip", tid, e)
            path.with_suffix(".part").unlink(missing_ok=True)
            continue
        rec = {"id": tid, "kind": "bgm", "path": str(path), "name": t["name"], "creator": t["artist_name"], "license": lic,
               "duration": t["duration"], "url": t["shareurl"], "source": "jamendo", "tags": tags,
               "attribution": f"\"{t['name']}\" by {t['artist_name']} (Jamendo, {t['license_ccurl']}) {t['shareurl']}"}
        idx.append(rec)
        out.append(rec)
        if len(out) >= n:
            break
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps(idx, indent=2), encoding="utf-8")
    return out
