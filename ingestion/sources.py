"""Source adapters. Each yields candidate dicts; `fetch` downloads and registers them.
Candidate keys: source, source_id, title, creator, url, license, attribution, download_url
"""
import subprocess
import sys

import requests

from config import settings as S
from db import store
from ingestion import rights_gate
from ingestion.common import UA, download, probe_duration, slug
from ingestion import queries


def _known(source: str, source_id: str) -> bool:
    return store.conn().execute("SELECT 1 FROM clips WHERE source=? AND source_id=?", (source, source_id)).fetchone() is not None


def pexels(query, n=5, page=1, portrait=False):
    """Yields up to n NEW usable results: already-known ids, short/long, low-res and people/brand results are skipped before download."""
    k = S.key("pexels")
    if not k:
        return
    params = {"query": query, "per_page": min(40, max(n * 4, 10)), "page": page, "size": "medium"}
    if portrait:
        params["orientation"] = "portrait"
    r = requests.get("https://api.pexels.com/videos/search", headers={"Authorization": k, **UA}, params=params, timeout=30)
    r.raise_for_status()
    got = 0
    for v in r.json().get("videos", []):
        if got >= n:
            break
        slug_text = v["url"].rstrip("/").rsplit("/", 1)[-1]
        ok, _ = queries.ok_meta(v.get("duration"), v.get("height") if not portrait else v.get("width"), slug_text)
        if not ok or _known("pexels", str(v["id"])):
            continue
        files = sorted([f for f in v["video_files"] if f["file_type"] == "video/mp4"],
                       key=lambda f: abs((f.get("height") or 0) - 1080))
        if not files:
            continue
        got += 1
        yield dict(source="pexels", source_id=str(v["id"]), title=f"pexels {query} {v['id']}",
                   creator=v["user"]["name"], url=v["url"], license="pexels",
                   attribution=f"Video by {v['user']['name']} on Pexels ({v['url']})",
                   download_url=files[0]["link"])


def pixabay(query, n=5, page=1, portrait=False):
    k = S.key("pixabay")
    if not k:
        return
    r = requests.get("https://pixabay.com/api/videos/", headers=UA,
                     params={"key": k, "q": query, "per_page": min(50, max(n * 4, 10)), "page": page}, timeout=30)
    r.raise_for_status()
    got = 0
    for v in r.json().get("hits", []):
        if got >= n:
            break
        vs = v["videos"]
        best = vs.get("large") or vs.get("medium") or vs.get("small")
        if not best or not best.get("url"):
            continue
        ok, _ = queries.ok_meta(v.get("duration"), best.get("height") or None, v.get("tags", ""), min_height=720 if not vs.get("large", {}).get("url") else 1080)
        if not ok or _known("pixabay", str(v["id"])):
            continue
        got += 1
        yield dict(source="pixabay", source_id=str(v["id"]), title=f"pixabay {query} {v['id']}",
                   creator=v["user"], url=v["pageURL"], license="pixabay",
                   attribution=f"Video by {v['user']} on Pixabay ({v['pageURL']})", download_url=best["url"])


def archive(query, n=5, page=1, portrait=False):
    """Internet Archive (no key). Public-domain / CC0 / CC-BY only."""
    q = (f'({query}) AND mediatype:movies AND '
         'licenseurl:*creativecommons*')
    r = requests.get("https://archive.org/advancedsearch.php", headers=UA, timeout=30,
                     params={"q": q, "fl[]": ["identifier", "title", "creator", "licenseurl"],
                             "rows": n * 3, "output": "json"})
    r.raise_for_status()
    got = 0
    for d in r.json()["response"]["docs"]:
        if got >= n:
            break
        ident = d["identifier"]
        meta = requests.get(f"https://archive.org/metadata/{ident}", headers=UA, timeout=30).json()
        mp4 = [f for f in meta.get("files", []) if f["name"].lower().endswith(".mp4")
               and 0 < int(f.get("size", 0)) < S.MAX_DOWNLOAD_MB * (1 << 20)]
        if not mp4:
            continue
        lic = d.get("licenseurl", "") or ""
        if isinstance(lic, list):
            lic = lic[0]
        if "/nc" in lic or "-nc" in lic or "-nd" in lic or "/nd" in lic or "/by-nc" in lic:
            continue  # NonCommercial / NoDerivatives not allowed
        lic = "publicdomain" if "publicdomain" in lic else "cc0" if "zero" in lic else "cc-by"
        creator = d.get("creator") or "unknown"
        creator = ", ".join(creator) if isinstance(creator, list) else creator
        title = d.get("title", ident)
        got += 1
        yield dict(source="archive", source_id=ident, title=str(title), creator=creator,
                   url=f"https://archive.org/details/{ident}", license=lic,
                   attribution=f"{title} by {creator}, Internet Archive ({d.get('licenseurl','')})",
                   download_url=f"https://archive.org/download/{ident}/{mp4[0]['name']}")


def youtube_cc(query, n=3, page=1, portrait=False):
    """Discover CC-BY videos via Data API, download via yt-dlp. Always lands in RIGHTS_HOLD."""
    k = S.key("youtube")
    if not k:
        return
    r = requests.get("https://www.googleapis.com/youtube/v3/search", headers=UA, timeout=30,
                     params={"key": k, "q": query, "part": "id", "type": "video", "videoLicense": "creativeCommon",
                             "videoDuration": "short", "maxResults": n, "safeSearch": "moderate"})
    r.raise_for_status()
    ids = [i["id"]["videoId"] for i in r.json().get("items", [])]
    if not ids:
        return
    r = requests.get("https://www.googleapis.com/youtube/v3/videos", headers=UA, timeout=30,
                     params={"key": k, "id": ",".join(ids), "part": "snippet,status"})
    r.raise_for_status()
    for v in r.json().get("items", []):
        if v["status"].get("license") != "creativeCommon":
            continue
        sn = v["snippet"]
        yield dict(source="youtube", source_id=v["id"], title=sn["title"], creator=sn["channelTitle"],
                   url=f"https://www.youtube.com/watch?v={v['id']}", license="youtube-cc-by",
                   attribution=f"\"{sn['title']}\" by {sn['channelTitle']} (CC BY) https://www.youtube.com/watch?v={v['id']}",
                   download_url=None)


ADAPTERS = {"pexels": pexels, "pixabay": pixabay, "archive": archive, "youtube": youtube_cc}


def fetch(c, cand: dict) -> tuple[int | None, str]:
    src = cand["source"]
    if store.downloads_today(c, src) >= S.DAILY_CAPS.get(src, 20):
        return None, "daily cap reached"
    dest = S.VAULT / src / f"{slug(cand['title'])}-{cand['source_id']}.mp4"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if cand["download_url"]:
        download(cand["download_url"], dest)
    else:  # yt-dlp
        out = subprocess.run([sys.executable, "-m", "yt_dlp", "-f", "mp4/bv*+ba/b", "--merge-output-format", "mp4",
                              "--max-filesize", f"{S.MAX_DOWNLOAD_MB}M", "--no-playlist", "-o", str(dest), cand["url"]],
                             capture_output=True, text=True)
        if out.returncode or not dest.exists():
            return None, f"yt-dlp failed: {out.stderr[-300:]}"
    dur = probe_duration(dest)
    if dur < S.MIN_CLIP_SEC:
        dest.unlink(missing_ok=True)
        return None, f"too short ({dur:.1f}s)"
    cid, created = store.add_clip(c, path=dest, duration=dur,
                                  **{k: cand[k] for k in ("source", "source_id", "title", "creator", "url", "license", "attribution")})
    if not created:
        dest.unlink(missing_ok=True)
        return cid, "duplicate"
    store.bump_downloads(c, src)
    state = rights_gate.run(c, cid)
    return cid, state
