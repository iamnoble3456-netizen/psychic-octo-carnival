"""Posting queue + scheduler. States: DRAFT -> APPROVED (human) -> SCHEDULED -> POSTED (| FAILED).
Nothing is scheduled without `cli.py approve`. All cadence caps live in config/schedule.json and are HARD limits."""
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

from config import settings as S
from db import store
from qc import inspector

CFG_PATH = S.ROOT / "config" / "schedule.json"
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def resolve_level(conf: dict, level: int | None = None) -> dict:
    """Overlay the active level's times/days on the base config. Hard caps are never touched by the level."""
    conf = json.loads(json.dumps(conf))
    lv = conf.get("levels", {}).get(str(level if level is not None else conf.get("level", 1)))
    if lv:
        conf["short"]["times"] = lv["short_times"]
        conf["long"]["days"] = lv["long_days"]
    return conf


def cfg(level: int | None = None) -> dict:
    return resolve_level(json.loads(CFG_PATH.read_text(encoding="utf-8")), level)


def _now() -> datetime:
    return datetime.now().astimezone()


def add(folder: str) -> int:
    f = Path(folder).resolve()
    pk = f / "packaging.json"
    if not pk.exists():
        raise SystemExit(f"{f} has no packaging.json (run: cli.py package {folder})")
    meta = json.loads(pk.read_text(encoding="utf-8"))
    kind = meta["kind"]
    info = json.loads((f / ("episode.json" if kind == "episode" else "short.json")).read_text(encoding="utf-8"))
    rep = json.loads(inspector.REPORT.read_text(encoding="utf-8")) if inspector.REPORT.exists() else {}
    q = rep.get(f"{'episode' if kind == 'episode' else 'short'}:{f.name}")
    if not q or not q["passed"]:
        raise SystemExit("QC has not passed for this folder; refusing to queue it")
    c = store.conn()
    try:
        c.execute("INSERT INTO posts(kind,folder,title,clip_ids,state,created,updated) VALUES(?,?,?,?, 'DRAFT',?,?)",
                  (kind, str(f), meta["title"], json.dumps(info["clips"]), time.time(), time.time()))
        c.commit()
    except Exception as e:
        raise SystemExit(f"already queued or error: {e}")
    return c.execute("SELECT id FROM posts WHERE folder=?", (str(f),)).fetchone()["id"]


def rows(states=None) -> list[dict]:
    c = store.conn()
    out = [dict(r) for r in c.execute("SELECT * FROM posts ORDER BY id")]
    return [r for r in out if not states or r["state"] in states]


def set_state(pid: int, state: str, **kw):
    c = store.conn()
    sets = ["state=?", "updated=?"] + [f"{k}=?" for k in kw]
    c.execute(f"UPDATE posts SET {', '.join(sets)} WHERE id=?", [state, time.time(), *kw.values(), pid])
    c.commit()


def approve(pid: int):
    r = next((x for x in rows() if x["id"] == pid), None)
    if not r or r["state"] != "DRAFT":
        raise SystemExit("only DRAFT posts can be approved")
    set_state(pid, "APPROVED")


# ---------- pure scheduling logic (unit-tested) ----------
def violations(existing: list[dict], kind: str, dt: datetime, clips: list[int], conf: dict) -> list[str]:
    """existing: [{kind, dt(datetime), clips(list)}]. Returns reasons this slot is NOT allowed."""
    caps, why = conf["caps"], []
    same_day = [e for e in existing if e["dt"].date() == dt.date()]
    if len(same_day) >= caps["max_uploads_per_day"]:
        why.append("max_uploads_per_day")
    if kind == "episode" and sum(e["kind"] == "episode" for e in same_day) >= caps["max_long_per_day"]:
        why.append("max_long_per_day")
    if kind == "short" and sum(e["kind"] == "short" for e in same_day) >= conf["short"]["max_per_day"]:
        why.append("max_short_per_day")
    gap = timedelta(hours=caps["min_gap_hours_same_kind"])
    if any(e["kind"] == kind and abs(e["dt"] - dt) < gap for e in existing):
        why.append("min_gap_same_kind")
    win = timedelta(days=caps["clip_reuse_days"])
    if any(abs(e["dt"] - dt) < win and set(e["clips"]) & set(clips) for e in existing):   # any kind: Shorts never repeat episode clips
        why.append("clip_reuse")
    if kind == "short":  # teaser rule: never before the episode that contains its clips
        for e in existing:
            if e["kind"] == "episode" and set(e["clips"]) & set(clips) and dt < e["dt"]:
                why.append("before_source_episode")
                break
    return why


def candidate_slots(kind: str, start: datetime, conf: dict):
    end = start + timedelta(days=conf["caps"]["horizon_days"])
    day = start.replace(hour=0, minute=0, second=0, microsecond=0)
    while day <= end:
        if kind == "episode":
            times = [conf["long"]["time"]] if DAYS[day.weekday()] in conf["long"]["days"] else []
        else:
            times = conf["short"]["times"]
        for t in times:
            h, m = map(int, t.split(":"))
            slot = day.replace(hour=h, minute=m)
            if start <= slot <= end:
                yield slot
        day += timedelta(days=1)


def plan(existing: list[dict], pending: list[dict], now: datetime, conf: dict) -> list[tuple[int, datetime | None, list[str]]]:
    """Assign each pending post (episodes first) the earliest allowed slot. Returns [(post_id, dt|None, reasons_if_none)]."""
    start = now + timedelta(hours=conf["caps"]["min_lead_hours"])
    placed, out = list(existing), []
    for p in sorted(pending, key=lambda x: (x["kind"] != "episode", x["id"])):
        got, last = None, []
        for dt in candidate_slots(p["kind"], start, conf):
            if dt < start:
                continue
            v = violations(placed, p["kind"], dt, p["clips"], conf)
            if not v:
                got = dt
                break
            last = v
        if got:
            placed.append({"kind": p["kind"], "dt": got, "clips": p["clips"]})
        out.append((p["id"], got, [] if got else (last or ["no slot inside horizon"])))
    return out


def _existing() -> list[dict]:
    ex = []
    for r in rows(("SCHEDULED", "POSTED")):
        if r["scheduled_at"]:
            ex.append({"kind": r["kind"], "dt": datetime.fromisoformat(r["scheduled_at"]), "clips": json.loads(r["clip_ids"])})
    return ex


def schedule(dry_run=False) -> list[str]:
    pend = [{"id": r["id"], "kind": r["kind"], "clips": json.loads(r["clip_ids"]), "title": r["title"]} for r in rows(("APPROVED",))]
    res = plan(_existing(), pend, _now(), cfg())
    lines = []
    for pid, dt, why in res:
        t = next(p["title"] for p in pend if p["id"] == pid)
        if dt:
            lines.append(f"#{pid} {dt:%a %Y-%m-%d %H:%M %Z}  {t[:60]}")
            if not dry_run:
                set_state(pid, "SCHEDULED", scheduled_at=dt.isoformat())
        else:
            lines.append(f"#{pid} NOT SCHEDULED ({', '.join(why)})  {t[:60]}")
    return lines


def due_for_upload(ahead_days: int = 7) -> list[dict]:
    lim = _now() + timedelta(days=ahead_days)
    return [r for r in rows(("SCHEDULED",)) if not r["youtube_id"] and datetime.fromisoformat(r["scheduled_at"]) <= lim]


def supply_days() -> tuple[float, dict]:
    """Estimated days of content left at the active level (see growth.runway_days)."""
    from publish import growth
    c = store.conn()
    unposted = [r for r in rows(("DRAFT", "APPROVED", "SCHEDULED")) if not r["youtube_id"]]
    unused = c.execute("SELECT COUNT(*) n FROM clips WHERE state NOT IN ('REJECTED','RIGHTS_HOLD','EPISODE_ASSEMBLED')").fetchone()["n"]
    info = {"unposted_shorts": sum(r["kind"] == "short" for r in unposted), "unposted_episodes": sum(r["kind"] == "episode" for r in unposted),
            "unused_clips": unused}
    return growth.runway_days(cfg(), info["unposted_shorts"], info["unposted_episodes"], unused), info
