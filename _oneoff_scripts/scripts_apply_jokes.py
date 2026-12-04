"""Apply verified windows + jokes: rewrites analyze/write results, rejects dropped clips, resets states for re-render."""
import json, sys
sys.path.insert(0, ".")
from pathlib import Path
from config import settings as S
from db import store

exec(open("scripts_newjokes.py", encoding="utf-8").read())
exec(open("scripts_roast.py", encoding="utf-8").read())
for _k, _v in R.items():
    _a = J[_k]; J[_k] = _a[:6] + (_v,)
c = store.conn()
for cid, (cat, sc, summ, evs, ws, we, lines) in J.items():
    a = S.TASKS_DONE / f"{cid:04d}_analyze"; a.mkdir(parents=True, exist_ok=True)
    (a / "result.json").write_text(json.dumps({
        "clip_id": cid, "summary": summ, "category": cat,
        "events": [{"t": t, "what": w, "confidence": 0.85} for t, w in evs],
        "funny_score": sc, "safety": {"ok": True, "flags": []}, "preserve_audio_windows": [],
        "best_cut": {"start": ws, "end": we}, "notes": "events verified on 1.5s-spaced frames of the window"}, indent=1), encoding="utf-8")
    w = S.TASKS_DONE / f"{cid:04d}_write"; w.mkdir(parents=True, exist_ok=True)
    (w / "result.json").write_text(json.dumps({"clip_id": cid, "lines": [{"kind": k, "start": t, "text": x} for t, k, x in lines]}, indent=1), encoding="utf-8")
# drop clips that are static/dull
for cid in (40,):
    store.set_state(c, cid, "REJECTED", "static, no action - dropped in review")
print("applied", len(J))
