# Skill: Nano Banana prompts - writing a sheet prompt that works in ONE try
Trigger: a new sheet is added to `config/sheets.json`, a figure is noted for a redo, or the human asks for "the prompt". The prompt
text is built by `production/assets/sheets.py` `prompt()` from the sheet's entry; you write the entry's words, the code adds the rules.
Reviewing what comes back is `skills/sheet-review.md`.

## How the human makes it (why every word matters)
- Nano Banana Pro inside Viggle. The human pastes the prompt TEXT ONLY: no picture is attached, ever. So the character is described
  in words (`chars.<char>.identity`), never "the attached picture" / "the reference".
- Every try costs a credit and credits run out (7 left on 2026-12-07). When credits are short, put the most important figures on
  the fewest sheets and hold the rest (`"later": true` on the note), and say so to the human.
- Settings the human picks: 16:9, the highest resolution (4K; 2K if 4K is not offered; never 1K). The rules line says it too.

## Get the text
```
python cli.py assets prompts        # writes assets/identity/sheets/<ID>.md for every sheet (+ README.md); refuses bad notes
```
Send the human the prompt block from `assets/identity/sheets/<ID>.md`, nothing else. Read it once yourself first, as the model will.

## Writing a figure line (the part you write)
- One line per figure, left to right, that reads on its own: no "figure 1", "the same as before", "the other leg".
- Start with the view when figures differ: "Side view facing the RIGHT side of the picture: ...". If every figure has the same view,
  the code states it once in the rules (`one_view`), so do not repeat it.
- Name what is VISIBLE, not the character's left/right: which sleeve crosses in front of the body, which hand sticks out behind,
  which way the nose points, the LEFT / RIGHT side of the picture. "Her left leg" failed four times in a row (M06).
- Mirror pairs (dance_1 / dance_2, walk strides): write dance_2 as "the mirror image of dance_1: ..." and still list what is on each
  side. If they come back the same way round, the human may keep one and the other is made with `--flip` (allowed).
- An exception for ONE figure only says so: "in this figure ONLY he holds his glasses in his hand" (clean_glasses / no_glasses).
  Without "ONLY" the model spreads it to every figure (or drops the glasses from the identity everywhere).
- Hands: say what each hand does. "Holds the bag by its handles in ONE hand, the other arm hangs free" (M14 got both hands).
- Liquids and glass: "the glass is a solid white cartoon shape, water fills the bottom quarter in solid light blue" (P10). Never
  transparent, never green.
- Exact angles the model ignores: say the visible result instead ("seen fully from the side, only one eye visible") - bow_3 at "45°"
  came back wrong twice.
- No quoted speech, no sound words, no "ha ha", no motion/speed lines (they get drawn on the clothes and cannot be cleaned).

## The rules the code adds (do not fight them; extend them in code if a new failure appears)
Same scale, each figure ~80% of the picture height, feet on one line, only a thin strip of green above the heads, wide gaps; flat
#00FF00; nothing green on the figures; glass/water/lenses solid; no words; each figure drawn exactly ONCE (no ghost head above or
behind); 16:9 4K. A new failure seen twice becomes a new rule line in `prompt()` plus a test in `tests/test_assets.py`.

## Before sending
- `python cli.py assets prompts` runs clean.
- The prompt has no "attached", "picture 1", quoted speech, "green" on a prop, or see-through object.
- The human knows how many sheets this round is, and which figures wait for a later round.
