import sys, json
sys.path.insert(0, ".")
from pathlib import Path
from PIL import Image, ImageDraw
P = Path("work/tasks/pending"); OUT = Path("work/montage"); OUT.mkdir(exist_ok=True, parents=True)
tasks = sorted(P.glob("*_analyze"))
def sheet(t):
    fr = sorted((t/"frames").glob("f_*.jpg"))
    pick = fr[::2][:6]
    W = 256
    im = Image.new("RGB", (W*3, W*2), "black")
    for i, f in enumerate(pick):
        x = Image.open(f); x.thumbnail((W, W))
        im.paste(x, ((i%3)*W + (W-x.width)//2, (i//3)*W + (W-x.height)//2))
    d = ImageDraw.Draw(im); cid = int(t.name[:4])
    dur = json.loads((t/"task.json").read_text())["duration"]
    d.rectangle([0,0,150,22], fill="black"); d.text((4,4), f"CLIP {cid}  {dur:.0f}s", fill="yellow")
    return im
for g in range(0, len(tasks), 6):
    grp = tasks[g:g+6]
    big = Image.new("RGB", (768*2, 512*3), "black")
    for i, t in enumerate(grp):
        big.paste(sheet(t), ((i%2)*768, (i//2)*512))
    big.save(OUT / f"m{g//6:02d}.jpg", quality=80)
    print(f"m{g//6:02d}.jpg", [int(t.name[:4]) for t in grp])
