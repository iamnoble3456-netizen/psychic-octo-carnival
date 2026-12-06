"""Local watcher (MiniCPM-o 4.5 via Ollama, $0). It VERIFIES claims; it does not invent facts.
For each claim (an analysed event, or a joke line anchored to a time) it looks at frames around that time and answers
yes / no / unclear. 'no' verdicts go to the agent inbox and appear in work/watch/<id>.json. The agent/human decides.
Mode: vision (frames) always; audio/video input is used only if the spike proved the backend supports it."""
import base64
import json
import subprocess
from pathlib import Path

import requests

from config import settings as S
from db import store

OLLAMA = "http://localhost:11434/api/chat"
WATCH_DIR = S.WORK / "watch"


def _frames(src: str, t0: float, n=6, step=1.0, h=384) -> list[str]:
    """base64 jpgs at t0, t0+step, ... of the SOURCE clip (source seconds)."""
    out = []
    for k in range(n):
        tt = max(t0 + k * step, 0)
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{tt:.2f}", "-i", src, "-frames:v", "1", "-vf", f"scale=-2:{h}",
                            "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True)
        if r.stdout:
            out.append(base64.b64encode(r.stdout).decode())
    return out


def ask(images: list[str], prompt: str, keep: str = "10m") -> dict:
    """Every vision question in the app: Gemini first, this local model as the fallback (review/vision.py)."""
    from review import vision
    return vision.ask(images, prompt, keep, local=ask_local)


def ask_local(images: list[str], prompt: str, keep: str = "10m") -> dict:
    r = requests.post(OLLAMA, timeout=300, json={
        "model": S.WATCHER_MODEL, "stream": False, "format": "json", "keep_alive": keep,
        "options": {"temperature": 0.1},
        "messages": [{"role": "user", "content": prompt, "images": images}]})
    r.raise_for_status()
    txt = r.json()["message"]["content"]
    try:
        return json.loads(txt)
    except Exception:
        return {"first_frame": None, "reason": "unparseable: " + txt[:80]}


def unload():
    requests.post(OLLAMA, timeout=60, json={"model": S.WATCHER_MODEL, "keep_alive": 0, "messages": []})


TOL = 1.0  # seconds: claimed vs seen time


def verify_claim(src: str, t: float, claim: str, narration: bool = False, tol: float = TOL) -> dict:
    """Frames are 1 s apart starting at t-2. Model reports the first frame (1-based) where the claim is TRUE.
    verdict: yes (seen within TOL of t) | shifted (seen, but earlier/later than claimed -> fix timing) | no (never seen)."""
    t0 = max(t - 2.0, 0)
    imgs = _frames(src, t0)
    p = (f"These {len(imgs)} frames are exactly 1 second apart, in order, from a short video clip. "
         f"Claim: \"{claim}\". In which frame number (1 to {len(imgs)}) does the claim FIRST become true? "
         "If it is not true in any frame answer null. Describe only what is visible; do not guess. "
         'Reply ONLY JSON: {"first_frame": <int or null>, "reason": "<=15 words"}')
    r = ask(imgs, p)
    ff = r.get("first_frame")
    if not isinstance(ff, int) or not 1 <= ff <= len(imgs):
        r["verdict"] = "unclear" if narration else "no"  # subjective commentary is not checkable; events are
    else:
        seen = t0 + (ff - 1)
        r["seen_t"] = round(seen, 1)
        if ff == 1:  # already true when the window opens = ongoing state, nothing to fix
            r["verdict"] = "yes"
        elif narration:  # a line may describe a state already true earlier; only flag if it speaks BEFORE the action is visible
            r["verdict"] = "early" if seen - t > tol else "yes"
        else:
            r["verdict"] = "yes" if abs(seen - t) <= TOL else "shifted"
    r["t"], r["claim"] = t, claim
    return r


def watch_clip(clip_id: int) -> dict:
    c = store.conn()
    row = c.execute("SELECT path FROM clips WHERE id=?", (clip_id,)).fetchone()
    a = json.loads((S.TASKS_DONE / f"{clip_id:04d}_analyze" / "result.json").read_text(encoding="utf-8"))
    cut = a["best_cut"]
    results = [verify_claim(row["path"], e["t"], e["what"]) for e in a["events"]]
    wr = S.TASKS_DONE / f"{clip_id:04d}_write" / "result.json"
    if wr.exists():  # joke lines tied to the picture: time within the cut -> source time
        for ln in json.loads(wr.read_text(encoding="utf-8"))["lines"]:
            if ln["kind"] == "closing":  # closings are commentary/CTA, not anchored to an action
                continue
            results.append(verify_claim(row["path"], cut["start"] + ln["start"], "Narration says: " + ln["text"], narration=True,
                                        tol=3.0 if ln["kind"] == "setup" else TOL))  # a setup may precede its action; a reaction may not
    unload()
    bad = [r for r in results if r["verdict"] in ("no", "shifted", "early")]
    rep = {"clip_id": clip_id, "checked": len(results), "mismatch": len(bad), "results": results}
    WATCH_DIR.mkdir(parents=True, exist_ok=True)
    (WATCH_DIR / f"{clip_id:04d}.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    for r in bad:
        store.agent_inbox("watcher_mismatch", f"clip {clip_id} t={r['t']:.1f} {r['verdict']}" + (f" (seen at {r['seen_t']})" if "seen_t" in r else "") + f": {r['claim'][:60]!r} -> {r.get('reason','')}", clip_id=clip_id)
    return rep
