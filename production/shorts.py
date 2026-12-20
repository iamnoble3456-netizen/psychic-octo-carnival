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
    cands = sorted(director.load_candidates(c, exclude=bumpers.reserved_clip_ids(), kind="any"), key=lambda x: -x["score"])
    shorts = []
    cta_len = max(v["dur"] for v in bumpers.pool("short_cta"))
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


def make_short(clips: list[dict], name: str | None = None, brief: dict | None = None) -> str:
    """clips: director candidates in play order."""
    c = store.conn()
    name = name or f"short_{int(time.time())}"
    sdir = S.WORK / "shorts" / name
    sdir.mkdir(parents=True, exist_ok=True)
    files, timeline, t = [], [], 0.0
    cta_b = bumpers.build("short_cta", layout="short", lines=(brief or {}).get("cta_lines"))
    cta = cta_b["path"]
    for cl in clips:
        files.append(render.render_clip(cl["row"]["id"], layout="short"))
    files.append(cta)
    raw = sdir / "raw.mp4"
    lst = director.concat(files, raw)
    director._raw_audio_check(raw, f"short:{sdir.name}")
    durs = [director._dur(f) for f in files]
    total = sum(durs)
    segs = [json.loads((S.WORK / "render" / f"{cl['row']['id']:04d}" / "voiced.json").read_text(encoding="utf-8"))["lines"] for cl in clips]
    segs.append(cta_b["lines"])
    for i, lines in enumerate(segs):
        for l in lines:
            timeline.append({"start": t + l["start"], "duration": l["duration"], "text": l["text"]})
        t += durs[i]
    bed = sdir / "bed.wav"
    used = bgm.make_bed(total, bed)
    final = sdir / "short.mp4"
    bgm.mix_under(raw, bed, final)
    from production import uhd
    uhd.upload_copy(final)                                           # short_4k.mp4: the upload file (4K only, 2026-12-19)
    first = segs[0][0]["text"]
    title = f"{first} #Shorts"
    attrs = [cl["row"]["attribution"] for cl in clips]
    a = store.conn().execute("SELECT attribution FROM clips WHERE id=?", (cta_b["clip_id"],)).fetchone()["attribution"]
    if a not in attrs:
        attrs.append(a)
    (sdir / "bumpers_used.json").write_text(json.dumps({"short_cta": {k: cta_b[k] for k in ("idx", "clip_id", "first_line")}}, indent=1), encoding="utf-8")
    bgm.record(used, str(sdir))
    music = bgm.attributions(used)
    (sdir / "description.txt").write_text(
        f"{title}\n\nLike if you got roasted. Comment which animal is you. Follow for more.\n#Shorts #animals #funny\n\n"
        "Clip credits:\n" + "\n".join("- " + a for a in attrs) +
        ("\n\nMusic credits:\n" + "\n".join("- " + a for a in music) if music else ""), encoding="utf-8")
    segments_found = sum(1 for ln in lst.read_text(encoding="utf-8").splitlines() if ln.startswith("file "))
    director._novelty(c, sdir, [cl["row"]["id"] for cl in clips], timeline)
    issues = inspector.qc_final(final, total, f"short:{name}", timeline, len(files), segments_found, max_sec=S.SHORT_MAX_SEC)
    (sdir / "short.json").write_text(json.dumps({"title": title, "clips": [cl["row"]["id"] for cl in clips],
                                                 "duration": total, "privacy": "UNLISTED"}, indent=2), encoding="utf-8")
    bumpers.record("short_cta", cta_b["idx"], str(sdir))
    pkg = packaging.package("short", sdir, [cl["row"]["id"] for cl in clips])
    fails = [i for i in issues if i["severity"] == "fail"]
    print(f"{name}: title='{pkg['title']}' {total:.1f}s, clips={[cl['row']['id'] for cl in clips]}, fails={len(fails)}")
    for i in issues:
        print(f"  [{i['severity']}] {i['check']}: {i['detail']}")
    return str(sdir)
