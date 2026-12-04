"""Review-only builder: voice, render and join a handful of clips into ONE video for the human to judge.
Writes work/review/<name>/ (review.mp4, lines.json, credits.txt). No DB state changes, no post row, so `ship` and the queue never see it.
Original sound is kept (audio="keep"); music is optional ("none" | "low")."""
import json
import subprocess
from pathlib import Path

from commentary import voice
from config import settings as S
from db import store
from production import director, render
from qc import inspector


def build(name: str, specs: list[dict], music: str = "none", min_sec: float = 0.0, layout: str = "wide", tight: bool = False) -> dict:
    """specs: [{clip_id, start, dur, lines:[{start,text,kind}]}]. Returns {path, seconds, qc, credits}."""
    c = store.conn()
    out = S.WORK / "review" / name
    out.mkdir(parents=True, exist_ok=True)
    segs, timeline, credits, offset = [], [], [], 0.0
    for i, sp in enumerate(specs):
        row = c.execute("SELECT path,title,creator,url FROM clips WHERE id=?", (sp["clip_id"],)).fetchone()
        d = out / f"seg{i:02d}"
        voiced, problems = voice.voice_lines([dict(l) for l in sp["lines"]], d, sp["dur"])
        if problems:
            raise SystemExit(f"clip {sp['clip_id']} line problems: {problems}")
        segs.append(render.render_segment(row["path"], sp["start"], sp["dur"], voiced, d, layout, audio="keep" if not tight else sp.get("audio", "duck"),
                                          tight=tight, events=sp.get("events")))
        seg_dur = director._dur(segs[-1])
        edited = json.loads(next(d.glob("edit_*.json")).read_text(encoding="utf-8"))["lines"] if tight else voiced
        timeline += [{"text": l["text"], "start": round(offset + l["start"], 2), "duration": l["duration"]} for l in edited]
        offset += seg_dur
        credits.append(f"{sp['clip_id']}: \"{row['title']}\" - {row['creator']} - {row['url']}")
    raw = out / "review_raw.mp4" if music != "none" else out / "review.mp4"
    director.concat(segs, raw)
    secs = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(raw)],
                                capture_output=True, text=True).stdout.strip())
    if music != "none":
        from production import bgm
        bed = out / "bed.wav"
        bgm.make_bed(secs, bed)
        final = out / "review.mp4"
        bgm.mix_under(raw, bed, final)
        raw = final
    issues = inspector.qc_final(raw, secs, f"review_{name}", timeline, len(segs), len(segs), silence_sev="warn",
                                min_sec=min_sec or None)
    (out / "lines.json").write_text(json.dumps({"lines": [t["text"] for t in timeline]}, indent=1), encoding="utf-8")
    (out / "credits.txt").write_text("\n".join(credits), encoding="utf-8")
    return {"path": str(raw), "seconds": round(secs, 1), "qc": issues, "credits": credits}
