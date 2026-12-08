# Skill: Sheet review - checking and importing the human's Nano Banana sheets
Trigger: the human sends a character sheet picture (a P.., M.., X.. or R.. sheet), or says "check this sheet", "keep both", "flip them",
"redo". Read `skills/assets.md` first (the library and the commands); this page is HOW to review, learned on the 2026-12-07 rounds.
Writing the prompt for a sheet is `skills/nano-banana-prompts.md`. Making a pose talk is `skills/talking-rig.md`.

## The rules that do not bend
- Every try costs the human a credit. Never ask for a sheet again just for one figure: note it, redo everything together at the end.
- Review at 100%. A near miss is NOT accepted by you and NOT renamed to fit: tell the human exactly what is off and let them decide
  ("keep" / "redo"). They have kept several; that is their call, never yours.
- Mirroring is allowed: a figure that is right but faces the wrong way is imported with `--flip` instead of a redo. Flipping fixes
  direction only, nothing else. Write it in the sheet's `note`.
- Never make a video from new art until the human has approved the sheet (`assets sheet <char>` -> they say approve).

## 1. Look at the sheet, figure by figure
Open the picture at full size and zoom on every figure. Check, in this order:
1. Count and order: the right number of figures, left to right as the spec lists them.
2. Each figure against its own description, every detail: pose, hands, what each hand holds, which way the face looks, open/closed
   mouth, the view (front / 3/4 / side / back).
3. Identity: same face, glasses, hair, clothes, colours and chunky big-head proportions as the reference (`ref_<char>.png`).
4. Clean: plain flat green, sharp lines, no text, no logo, no frame, nothing green on the figure (it gets keyed out).

Failure modes seen so far (look for them on purpose):
| Seen | What it looks like | What to do |
|---|---|---|
| ghost head | a second faded / cut-off copy of a head or hair above or behind a figure | not accepted; the prompt now forbids it, note it |
| see-through glass | lenses, a glass or water drawn transparent, green shows through | keyed out = holes; note it (solid shapes only) |
| same-side mirror pair | dance_1 / dance_2 (or walk strides) drawn the same way round | import one, make the other with `--pick` + `--flip` |
| wrong view | "side view" drawn as 3/4 (bow_3), back view as front | note it with the view words |
| both hands | "bag in one hand" drawn with both hands on it | note it, "in ONE hand, the other hand free" |
| drawn-in colour | a yellow / khaki strip painted INTO the drawing (laugh) | a touch-up box in `config/sheets.json` `touchups`, see 4 |
| motion lines on clothes | speed lines drawn over the trousers (sit_laugh) | cannot be cleaned; note it |
| quoted speech | "Hello!" written as text | note it; prompts never quote speech |
| too small | `take` says "figures about N px tall: under ..." | upscale first, see 3 |

## 2. Note the wrong ones (do not ask for a redo yet)
In `config/sheets.json`, the sheet's `missing`: `{"<fid>": {"why": "what was wrong", "add": "extra words that fix it"}}`, and the
sheet `status: "redo: ..."`. The note must read on its own (no "figure 1"). Add `"later": true` to keep a figure out of the next round
(the human's credits are short; `sheets.missing(now=True)` skips it). Fix the figure's wording right away so the combined sheet is
right. `python cli.py assets prompts` refuses a bad note.

## 3. Import the good ones
```
python cli.py assets take <ID>                                   # the sheet at assets/inbox/sheets/<ID>.png
python cli.py assets take <ID> --file assets/inbox/sheets/redo/<ID>_v2.png --only a,b    # just these figures from another take
python cli.py assets take <ID> --pick a=1,b=1 --flip b           # fused figures / a mirror pair from one drawing
python cli.py assets take <ID> --only a,b --flip b               # b is right but faces the wrong way
python cli.py assets take <ID> --force                           # problems listed, human decided to keep it anyway
```
- `take` prints the problems it found and refuses without `--force`. "Under N px": the download came out small (1K). Upscale it with
  the local Real-ESRGAN (`assets/models/RealESR-AnimeVideo-x4v3.onnx`, x3, ~7 s), save next to it as `<ID>_up.png`, import with
  `--file`:
  ```
  .venv\Scripts\python -c "import sys,numpy as np;from PIL import Image;from production import identity;a=np.asarray(Image.open(sys.argv[1]).convert('RGBA'));Image.fromarray(identity.upscale(a)[...,:3]).save(sys.argv[2])" assets/inbox/sheets/redo/R8.png assets/inbox/sheets/redo/R8_up.png
  ```
- Always open the preview `take` prints and look at every baked figure on its own (holes, green edges, missing hands, cut feet).
- Combined sheets (R..) import each figure back under its own sheet and id and mark it made; the last one sets that sheet `done`.

## 4. Spots after baking
The bake already fills pinholes, despills, turns hair gaps to hair, and recolours small green-cast spots inside the figure
(`sheets.green_cast_spots`). A colour the MODEL painted into the drawing is not a key problem: add a box (x0, y0, x1, y1 in the baked
pose's pixels) under `touchups` in `config/sheets.json` (`"prof/laugh": [[319, 620, 326, 647]]`) and import again with `--force`.
Never widen the global rule to catch one spot: it ate Marie's gold pendant and the prof's trouser highlights before.

## 5. When every sheet is in
```
python cli.py assets redo            # freezes the noted figures into combined sheets, numbered after the highest R id
python cli.py assets prompts         # writes assets/identity/sheets/R<n>.md (the prompt to paste)
```
`redo` refuses while a combined sheet is still open; `--force` plans again (the open R ids are replaced). Give the human the prompt
text of each R sheet (`skills/nano-banana-prompts.md`), at most as many sheets as they have credits, the most important figures first.

## 6. Before you say done
- New Marie stills: rebuild her mouth rig and look at it (`skills/talking-rig.md`).
- `.venv\Scripts\python -m pytest -q` passes. Tests must not hard-code which figures are made or missing (that data changes every
  round): seed the entries a test needs.
- `git status --short assets/teacher2` is empty.
- Tell the human: what was imported, what was noted and why, which near misses need their yes, what is held for later. Nothing is
  committed until they say so.
