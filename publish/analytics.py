"""Pull performance numbers for POSTED videos and store snapshots in the `metrics` table.
Data API (views/likes/comments) works with the existing login. The Analytics API (average view %, subscribers) needs the optional
scope from `cli.py auth --analytics`; without it those fields stay empty and growth.evaluate() only holds."""
from datetime import datetime, timezone

from db import store
from publish import queue, youtube


def _posted() -> list[dict]:
    return [r for r in queue.rows(("POSTED",)) if r["youtube_id"]]


def pull() -> list[str]:
    from googleapiclient.discovery import build
    rows = _posted()
    if not rows:
        return ["nothing posted yet"]
    creds = youtube.credentials()
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    stats = {}
    for i in range(0, len(rows), 50):
        ids = [r["youtube_id"] for r in rows[i:i + 50]]
        for it in yt.videos().list(part="statistics", id=",".join(ids)).execute().get("items", []):
            stats[it["id"]] = it["statistics"]
    an = None
    if creds.has_scopes([youtube.ANALYTICS_SCOPE]):
        an = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
    c = store.conn()
    out = []
    now = datetime.now(timezone.utc).isoformat()
    for r in rows:
        st = stats.get(r["youtube_id"])
        if not st:
            out.append(f"#{r['id']} not found on YouTube (private/deleted?)")
            continue
        pct = sec = subs = None
        if an:
            try:
                start = (r["scheduled_at"] or now)[:10]
                rep = an.reports().query(ids="channel==MINE", startDate=start, endDate=now[:10], filters=f"video=={r['youtube_id']}",
                                         metrics="averageViewPercentage,averageViewDuration,subscribersGained").execute()
                if rep.get("rows"):
                    pct, sec, subs = rep["rows"][0]
            except Exception as e:  # analytics lags 1-2 days and can refuse; keep the Data API numbers
                out.append(f"#{r['id']} analytics unavailable: {str(e)[:80]}")
        c.execute("INSERT INTO metrics(post_id,taken_at,views,likes,comments,avg_view_pct,avg_view_sec,subs_gained) VALUES(?,?,?,?,?,?,?,?)",
                  (r["id"], now, int(st.get("viewCount", 0)), int(st.get("likeCount", 0)), int(st.get("commentCount", 0)), pct, sec, subs))
        out.append(f"#{r['id']} views={st.get('viewCount', 0)} likes={st.get('likeCount', 0)} comments={st.get('commentCount', 0)}"
                   + (f" avg_view={pct:.0f}%" if pct is not None else ""))
    c.commit()
    return out


def latest() -> dict[int, dict]:
    """Newest snapshot per post id."""
    c = store.conn()
    out = {}
    for m in c.execute("SELECT * FROM metrics ORDER BY id"):
        out[m["post_id"]] = dict(m)
    return out
