import json, subprocess, sys
sys.path.insert(0, ".")
from pathlib import Path
from PIL import Image, ImageDraw
from db import store
c = store.conn()
M = json.load(open("work/motion.json"))
W = 12.0
out = Path("work/win"); out.mkdir(exist_ok=True, parents=True)
wins = {}
for k, v in M.items():
    cid, dur = int(k), v["dur"]
    if cid in (3,4): continue
    pk = v["peaks"][0]["t"] if v["peaks"] else dur/2
    if dur <= W + 1:
        s, e = 0.0, round(dur - 0.1, 1)
    else:
        s = round(min(max(pk - 4, 0), dur - W), 1); e = round(s + W, 1)
    wins[cid] = (s, e)
json.dump(wins, open("work/windows.json", "w"))
ids = sorted(wins)
def tile(cid):
    s, e = wins[cid]; path = c.execute("SELECT path FROM clips WHERE id=?", (cid,)).fetchone()["path"]
    n = 8; ts = [s + (e - s) * (i + 0.5) / n for i in range(n)]
    im = Image.new("RGB", (4 * 320, 2 * 180 + 0), "black")
    for i, t in enumerate(ts):
        f = out / f"tmp_{cid}_{i}.jpg"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf", "scale=320:180:force_original_aspect_ratio=decrease", str(f)])
        x = Image.open(f); im.paste(x, ((i % 4) * 320 + (320 - x.width) // 2, (i // 4) * 180))
        d = ImageDraw.Draw(im); d.rectangle([(i%4)*320, (i//4)*180, (i%4)*320+70, (i//4)*180+14], fill="black")
        d.text(((i%4)*320+3, (i//4)*180+2), f"{t - s:4.1f}s", fill="yellow"); f.unlink()
    d = ImageDraw.Draw(im); d.rectangle([0, 346, 150, 360], fill="red"); d.text((3, 347), f"CLIP {cid} win {s}-{e}", fill="white")
    return im
for g in range(0, len(ids), 4):
    big = Image.new("RGB", (1280, 360 * 4), "black")
    grp = ids[g:g+4]
    for i, cid in enumerate(grp): big.paste(tile(cid), (0, i * 360))
    big.save(out / f"w{g//4:02d}.jpg", quality=82); print(f"w{g//4:02d}", grp, flush=True)
