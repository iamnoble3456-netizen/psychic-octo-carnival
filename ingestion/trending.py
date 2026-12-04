"""Discover worldwide trending and 'forgotten viral' short videos (YouTube Data API, read-only) and, on request, fetch chosen ones
into RIGHTS_HOLD for the human's review. Nothing here releases a hold or posts anything. Use only with your own API key."""
import re
from datetime import datetime, timezone

import requests

from config import settings as S
from ingestion.common import UA

REGIONS = ["US", "GB", "CA", "AU", "NZ", "IE", "ZA", "NG"]   # India is excluded on purpose (human's rule)
CATEGORIES = {"23": "Comedy", "24": "Entertainment", "22": "People & Blogs"}
MAX_SEC = 90
INDIC_LANGS = {"hi", "ta", "te", "bn", "mr", "gu", "kn", "ml", "pa", "ur", "or", "as", "sa", "ne", "si", "hi-latn"}
INDIA_WORDS = ("india", "indian", "desi", "bhai", "bharat", "hindi", "bollywood", "mumbai", "delhi", "punjabi", "pahadi", "ganpati",
               "mummy", "papa ke", "shree", "ram ", "sheru", "jugaad", "tamil", "telugu", "kerala", "bengali", "kolkata", "bangalore",
               "chennai", "hyderabad", "pakistan", "karachi", "lahore", "bangladesh", "dhaka", "nepal")
# signs of an edited/captioned repost instead of raw footage
EDIT_WORDS = ("pov", "bro ", "bro,", "edit", "compilation", "part 2", "tiktok", "fyp", "viral", "trending", "reaction", "aura", "meme",
              "#shorts", "#funny", "#comedy", "💀", "🥀", "😭", "🔥")
RAW_QUERIES = ["caught on camera funny", "security camera funny moment", "doorbell camera funny", "dashcam funny", "live tv fail",
               "news reporter blooper", "unexpected moment caught on camera", "raw footage funny", "wedding fail caught on camera",
               "surveillance camera funny"]


def is_indian(title: str = "", desc: str = "", tags=(), channel: str = "", country: str = "", lang: str = "", audio_lang: str = "") -> bool:
    """True for anything with an India link: channel country, Indic language/script, or India-related words."""
    if (country or "").upper() == "IN":
        return True
    for lg in (lang, audio_lang):
        if lg and lg.lower().split("-")[0] in INDIC_LANGS:
            return True
    text = " ".join([title, desc[:500], " ".join(tags or ()), channel])
    if any(0x0900 <= ord(ch) <= 0x0DFF for ch in text):     # Devanagari ... Malayalam scripts
        return True
    low = " " + text.lower() + " "
    return any(w in low for w in INDIA_WORDS)


EDIT_TITLE_WORDS = ("ranking", "top ", "best of", "best ", "moments", "compilation", "try not to", "funniest", "part ", "vs ", "challenge",
                    "prank", "skit", "ft.", "feat", "official", "trailer", "episode", "podcast", "interview")


def looks_edited(title: str, desc: str = "") -> bool:
    """Edited/captioned/scripted signs in the title: emoji, hashtags, meme words, compilation/ranking/prank wording."""
    low = " " + title.lower() + " "
    if any(ord(ch) >= 0x1F000 or 0x2600 <= ord(ch) <= 0x27BF or 0x2B00 <= ord(ch) <= 0x2BFF for ch in title):
        return True
    return any(w in low for w in EDIT_WORDS) or any(w in low for w in EDIT_TITLE_WORDS) or title.count("#") >= 1


def iso_seconds(d: str) -> float:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return 0.0
    dd, h, mi, s = (int(x or 0) for x in m.groups())
    return dd * 86400 + h * 3600 + mi * 60 + s


def velocity(views: int, published: str, now: datetime | None = None) -> tuple[float, float]:
    """(age_days, views per day). Old videos with a high rate are the 'forgotten viral' ones."""
    now = now or datetime.now(timezone.utc)
    age = max((now - datetime.fromisoformat(published.replace("Z", "+00:00"))).total_seconds() / 86400, 0.5)
    return age, views / age


def _get(path: str, **params) -> dict:
    k = S.key("youtube")
    if not k:
        raise SystemExit("YOUTUBE_API_KEY not set")
    r = requests.get(f"https://www.googleapis.com/youtube/v3/{path}", headers=UA, params={"key": k, **params}, timeout=30)
    r.raise_for_status()
    return r.json()


def _countries(channel_ids: list[str]) -> dict[str, str]:
    out = {}
    ids = sorted(set(channel_ids))
    for i in range(0, len(ids), 50):
        try:
            for it in _get("channels", part="snippet", id=",".join(ids[i:i + 50])).get("items", []):
                out[it["id"]] = it["snippet"].get("country", "")
        except Exception:
            pass
    return out


def _cands(items: list[dict], region: str, why: str, raw_only: bool = True) -> list[dict]:
    pre = []
    for v in items:
        sec = iso_seconds(v.get("contentDetails", {}).get("duration", ""))
        if not (6 <= sec <= MAX_SEC):
            continue
        sn, st = v["snippet"], v.get("statistics", {})
        if is_indian(sn["title"], sn.get("description", ""), sn.get("tags"), sn.get("channelTitle", ""), "",
                     sn.get("defaultLanguage", ""), sn.get("defaultAudioLanguage", "")):
            continue
        if raw_only and looks_edited(sn["title"], sn.get("description", "")):
            continue
        views = int(st.get("viewCount", 0))
        age, vel = velocity(views, sn["publishedAt"])
        pre.append({"id": v["id"], "title": sn["title"], "channel": sn["channelTitle"], "channel_id": sn["channelId"], "views": views,
                    "age_days": round(age), "per_day": round(vel), "seconds": round(sec), "region": region, "why": why,
                    "license": v.get("status", {}).get("license", ""), "url": f"https://www.youtube.com/watch?v={v['id']}"})
    cc = _countries([p["channel_id"] for p in pre])
    return [p for p in pre if cc.get(p["channel_id"], "").upper() != "IN"]


def discover(regions: list[str] | None = None, per: int = 10, raw_only: bool = True, charts: bool = True) -> list[dict]:
    """Raw-footage search: security/doorbell/dash cameras, live TV slips... in each region (never India), plus the trending charts.
    Edited/captioned reposts and anything India-linked are dropped before download."""
    regions = regions or REGIONS
    found = {}
    year = datetime.now(timezone.utc).year
    for rg in regions:
        for q in RAW_QUERIES:
            try:
                d = _get("search", part="id", q=q, type="video", videoDuration="short", order="viewCount", regionCode=rg,
                         relevanceLanguage="en", maxResults=15, safeSearch="moderate")
                ids = [i["id"]["videoId"] for i in d.get("items", [])]
                if ids:
                    v = _get("videos", part="snippet,contentDetails,statistics,status", id=",".join(ids))
                    for c in _cands(v.get("items", []), rg, f"raw: {q}", raw_only):
                        found.setdefault(c["id"], c)
            except Exception:
                continue
        for cat, name in (CATEGORIES.items() if charts else ()):
            try:
                d = _get("videos", part="snippet,contentDetails,statistics,status", chart="mostPopular", regionCode=rg, videoCategoryId=cat,
                         maxResults=50)
            except Exception:
                continue   # some regions/categories have no chart
            for c in _cands(d.get("items", []), rg, f"trending {name}", raw_only):
                found.setdefault(c["id"], c)
    ranked = sorted(found.values(), key=lambda c: -c["per_day"])[:max(per * 4, per)]
    try:   # search.list costs 100 quota units per call: keep the last result so --fetch does not search again
        (S.WORK / "trending_cache.json").write_text(json.dumps(ranked), encoding="utf-8")
    except Exception:
        pass
    return ranked


def cached() -> dict:
    try:
        return {x["id"]: x for x in json.loads((S.WORK / "trending_cache.json").read_text(encoding="utf-8"))}
    except Exception:
        return {}


def screen(c, clip_id: int) -> dict:
    """Ask the local vision model whether the clip has burned-in captions / text overlays / a watermark. A yes rejects it (our own
    filter: it never releases anything). Returns the verdict; needs Ollama running, otherwise {'checked': False}."""
    from review import watcher
    row = c.execute("SELECT path, duration FROM clips WHERE id=?", (clip_id,)).fetchone()
    try:
        imgs = watcher._frames(row["path"], max(row["duration"] * 0.15, 0.5), n=4, step=max(row["duration"] * 0.2, 1.0))
        ans = watcher.ask(imgs, "Look at these video frames. Reply JSON {\"captions\": true/false, \"watermark\": true/false, "
                                "\"edited_meme\": true/false}. captions = large burned-in subtitles or text overlays on the picture; "
                                "watermark = a logo or account name stamped on the video; edited_meme = emoji/sticker/split-screen edit.")
    except Exception as e:
        return {"checked": False, "reason": str(e)[:80]}
    bad = bool(ans.get("captions") or ans.get("watermark") or ans.get("edited_meme"))
    if bad:
        from db import store
        store.set_state(c, clip_id, "REJECTED", f"overlay screen: {ans}")
    return {"checked": True, "rejected": bad, **{k: ans.get(k) for k in ("captions", "watermark", "edited_meme")}}


def to_hold(c, cand: dict):
    """Download one candidate with yt-dlp and register it. License is recorded as what YouTube says; the rights gate puts anything
    that is not an auto-approved license into RIGHTS_HOLD. Returns (clip_id, state)."""
    from ingestion import sources
    lic = "youtube-cc-by" if cand.get("license") == "creativeCommon" else "youtube-standard"
    return sources.fetch(c, dict(source="youtube", source_id=cand["id"], title=cand["title"], creator=cand["channel"], url=cand["url"],
                                 license=lic, attribution=f"\"{cand['title']}\" by {cand['channel']} {cand['url']}", download_url=None))
