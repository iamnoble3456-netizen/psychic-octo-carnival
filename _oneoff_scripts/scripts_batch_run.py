import json, sys, shutil
sys.path.insert(0, ".")
from pathlib import Path
from config import settings as S
from db import store
from prep import tasks
from commentary import voice
from production import render, bumpers
from qc import inspector
exec(open("scripts_newjokes.py", encoding="utf-8").read())
c = store.conn()
reserved = bumpers.reserved_clip_ids()
ids = [i for i in sorted(J) if i not in reserved]
ok = 0
for cid in ids:
    try:
        row = c.execute("SELECT state FROM clips WHERE id=?", (cid,)).fetchone()
        if row["state"] == "RIGHTS_VERIFIED":
            store.set_state(c, cid, "ANALYZED")
        probs = voice.voice_clip(cid)
        if probs: print(cid, "TIMING", probs, flush=True); continue
        render.render_clip(cid, "wide")
        iss = inspector.qc_clip(cid)
        bad = [i for i in iss if i["severity"] == "fail"]
        print(cid, "OK" if not bad else f"QCFAIL {bad}", flush=True); ok += not bad
    except BaseException as e:
        print(cid, "ERR", repr(e)[:200], flush=True)
print("DONE ok=%d of %d" % (ok, len(ids)), flush=True)
