"""Shorts: vertical 1080x1920, <= SHORT_MAX_SEC, teasing hook in the first second, CTA at the end, continuous music."""
import json
import time
from pathlib import Path

from config import settings as S
from db import store
from production import packaging, bgm, bumpers, director, render
from qc import inspector


def plan(count: int = 3, per_short_sec: float = 50.0):
    """Greedy: best-scoring clips first, packed into shorts <= per_short_sec of clip time (CTA added on top)."""
    c = store.conn()
    cands = sorted(director.load_candidates(c, exclude=bumpers.reserved_clip_ids()), key=lambda x: -x["score"])
    shorts = []
    cta_len = bumpers.config()["short_cta"]["dur"]
    budget = min(per_short_sec, S.SHORT_MAX_SEC - cta_len - 1)
    pool = list(cands)
    for _ in range(count):
        cur, used = [], 0.0
        for cl in list(pool):
            if used + cl["dur"] <= budget:
                cur.append(cl); used += cl["dur"]; pool.remove(cl)
        if cur:
            shorts.append(cur)
    return shorts


def make_short(clips: list[dict], name: str | None = None) -> str:
    """clips: director candidates in play order."""
    c = store.conn()
    name = name or f"short_{int(time.time())}"
    sdir = S.WORK / "shorts" / name
    sdir.mkdir(parents=True, exist_ok=True)
    files, timeline, t = [], [], 0.0
    cta = bumpers.build("short_cta", layout="short")
    for cl in clips:
        files.append(render.render_clip(cl["row"]["id"], layout="short"))
    files.append(cta)
    raw = sdir / "raw.mp4"
    lst = director.concat(files, raw)
    director._raw_audio_check(raw, f"short:{sdir.name}")
    durs = [director._dur(f) for f in files]
    total = sum(durs)
    segs = [json.loads((S.WORK / "render" / f"{cl['row']['id']:04d}" / "voiced.json").read_text(encoding="utf-8"))["lines"] for cl in clips]
    segs.append(json.loads((S.WORK / "render" / "_short_cta" / "voiced.json").read_text(encoding="utf-8"))["lines"])
    for i, lines in enumerate(segs):
        for l in lines:
            timeline.append({"start": t + l["start"], "duration": l["duration"], "text": l["text"]})
        t += durs[i]
    bed = sdir / "bed.wav"
    used = bgm.make_bed(total, bed)
    final = sdir / "short.mp4"
    bgm.mix_under(raw, bed, final)
    first = segs[0][0]["text"]
    title = f"{first} #Shorts"
    attrs = [cl["row"]["attribution"] for cl in clips]
    for cid in sorted(bumpers.reserved_clip_ids()):
        a = store.conn().execute("SELECT attribution FROM clips WHERE id=?", (cid,)).fetchone()["attribution"]
        if a not in attrs and cid == bumpers.config()["short_cta"]["clip_id"]:
            attrs.append(a)
    music = bgm.attributions(used)
    (sdir / "description.txt").write_text(
        f"{title}\n\nLike if you got roasted. Comment which animal is you. Follow for more.\n#Shorts #animals #funny\n\n"
        "Clip credits:\n" + "\n".join("- " + a for a in attrs) +
        ("\n\nMusic credits:\n" + "\n".join("- " + a for a in music) if music else ""), encoding="utf-8")
    segments_found = sum(1 for ln in lst.read_text(encoding="utf-8").splitlines() if ln.startswith("file "))
    issues = inspector.qc_final(final, total, f"short:{name}", timeline, len(files), segments_found, max_sec=S.SHORT_MAX_SEC)
    (sdir / "short.json").write_text(json.dumps({"title": title, "clips": [cl["row"]["id"] for cl in clips],
                                                 "duration": total, "privacy": "UNLISTED"}, indent=2), encoding="utf-8")
    pkg = packaging.package("short", sdir, [cl["row"]["id"] for cl in clips])
    fails = [i for i in issues if i["severity"] == "fail"]
    print(f"{name}: title='{pkg['title']}' {total:.1f}s, clips={[cl['row']['id'] for cl in clips]}, fails={len(fails)}")
    for i in issues:
        print(f"  [{i['severity']}] {i['check']}: {i['detail']}")
    return str(sdir)
