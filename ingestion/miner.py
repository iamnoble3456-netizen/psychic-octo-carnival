"""Gemini long-video miner (OPTIONAL, paid-tier-safe caps). Finds <=15 s funny/animal highlight windows inside a long local video,
cuts them with ffmpeg into the vault and registers each cut through the normal rights gate (YouTube-CC cuts stay RIGHTS_HOLD).
Key from env only; a daily minutes cap protects the quota."""
import json
import re
import subprocess
import time
from pathlib import Path

from config import settings as S
from db import store
from ingestion import rights_gate
from ingestion.common import probe_duration, slug

LOG = S.WORK / "miner_usage.json"
PROMPT = (
    "You are scouting a long video for clips for a funny-animal compilation. Find up to {n} separate moments of at most "
    "{max_len} seconds each where an animal does something funny, surprising or very cute, with the action clearly visible "
    "and a clean start/end. Prefer moments that need no speech context. Skip logos, ads, text-heavy moments, people's faces "
    "as the focus, and anything unsafe. Reply ONLY JSON: "
    '{{"highlights":[{{"start":"MM:SS","end":"MM:SS","what":"<=15 words, only what is visible"}}]}}')


def _secs(t: str) -> float:
    parts = [float(x) for x in t.strip().split(":")]
    return sum(p * 60 ** i for i, p in enumerate(reversed(parts)))


def _used_today() -> float:
    d = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else {}
    return d.get(time.strftime("%Y-%m-%d"), 0.0)


def _bump(mins: float):
    d = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else {}
    k = time.strftime("%Y-%m-%d")
    d[k] = d.get(k, 0.0) + mins
    LOG.write_text(json.dumps(d), encoding="utf-8")


def mine(video: str, license: str, attribution: str, url: str, creator: str = "unknown", n: int = 6, max_len: int = 15, probe: bool = False):
    key = S.key("gemini")
    if not key:
        raise SystemExit("GEMINI_API_KEY not set")
    v = Path(video)
    mins = probe_duration(v) / 60
    if _used_today() + mins > S.MINER_MAX_MIN_PER_DAY:
        raise SystemExit(f"daily miner cap ({S.MINER_MAX_MIN_PER_DAY} min) would be exceeded")
    from google import genai
    client = genai.Client(api_key=key)
    f = client.files.upload(file=str(v))
    while f.state and f.state.name == "PROCESSING":
        time.sleep(5)
        f = client.files.get(name=f.name)
    for attempt in range(5):   # 503 "high demand" is transient: back off and retry
        try:
            resp = client.models.generate_content(model=S.GEMINI_MODEL, contents=[f, PROMPT.format(n=n, max_len=max_len)],
                                                  config={"response_mime_type": "application/json", "temperature": 0.2})
            break
        except Exception as e:
            if attempt == 4 or not any(c in str(e) for c in ("503", "429", "UNAVAILABLE")):
                raise
            time.sleep(15 * (attempt + 1))
    try:
        client.files.delete(name=f.name)
    except Exception:
        pass
    _bump(mins)
    hl = json.loads(resp.text)["highlights"]
    if probe:   # test mode: show what Gemini found, cut and register nothing
        return [(0, "probe", f"{h['start']}-{h['end']} {h['what']}") for h in hl[:n]]
    c = store.conn()
    out = []
    for i, h in enumerate(hl[:n]):
        s0, e0 = _secs(h["start"]), min(_secs(h["end"]), _secs(h["start"]) + max_len)
        if e0 - s0 < S.MIN_CLIP_SEC:
            continue
        dest = S.VAULT / "mined" / f"{slug(v.stem)}-{int(s0)}-{int(e0)}.mp4"
        dest.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{s0:.2f}", "-to", f"{e0:.2f}", "-i", str(v), "-c:v", "libx264",
                            "-crf", "18", "-c:a", "aac", str(dest)], capture_output=True, text=True)
        if r.returncode:
            continue
        cid, created = store.add_clip(c, source="mined", source_id=f"{slug(v.stem)}:{int(s0)}", title=f"{v.stem} @{int(s0)}s ({h['what'][:40]})",
                                      creator=creator, url=url, license=license, attribution=attribution, path=dest,
                                      duration=probe_duration(dest))
        state = rights_gate.run(c, cid) if created else "duplicate"
        out.append((cid, state, h["what"]))
    return out
