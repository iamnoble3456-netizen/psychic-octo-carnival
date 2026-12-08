# Skill: Talking rig - making a pose lip-sync (`production/rig.py`)
Trigger: new stills were imported for a character (after `assets take`), a pose talks with the mouth in the wrong place, or a script
needs a character to talk in a pose. Importing the art is `skills/sheet-review.md`; the library is `skills/assets.md`.

## How it works
- `rig.compose(char, pose, v)` gives one frame: the pose with mouth shape `v` (the 9 `teacher2.VISEMES`, `rest` = the drawing as is).
- **marie**: mouths are drawn by code in her style. Her mouth in each pose comes from `assets/rig/marie/rig.json`
  (pose -> `mouth` box, `tilt`, `match`), found by template-matching her idle mouth (`SEED`). A pose with `mouth: null` carries
  `no_lipsync` = `hidden` / `drawn` / `not found` and is shown as drawn (never talking).
- **prof**: his own drawn mouth chart on the moustache, `teacher2.compose`. `assets/teacher2` and `production/teacher2.py` must not
  change (the dark-traits long video has to rebuild identically): `git status --short assets/teacher2` stays empty.

## Mouth timing (which mouth on which frame)
- Scripts of style >= 2 (`"style": 2` in `config/niche_a2_long/<key>.json`): **Rhubarb Lip Sync** reads each recorded line plus its
  text (`visemes.rhubarb_segments`, cached as `work/niche_a2_long/voice/rhubarb_<key>.json`). Style 1 (dark-traits) keeps the
  Whisper word timing so it rebuilds identically. Without Rhubarb, or if it fails on a line, the Whisper timing is used.
- Rhubarb lives in `tools/rhubarb/` (not in git, 87 MB). To reinstall, unpack the Windows zip from the v1.14.0 GitHub release with
  Python's `zipfile`: a shell `unzip` left its speech model as zeros once ("Header format error ... transition_matrices").
- Its shapes map one to one onto our 9 mouths (`visemes.RHUBARB_MAP`, tested): A mbp, B ee (clenched teeth), C e, D a, E o, F u,
  G fv (upper teeth on the lower lip), H l (tongue), X rest. A new character must draw all 9 so that no two look the same.

## After new Marie stills
```
.venv\Scripts\python -c "from production import rig; rig.build('marie')"
.venv\Scripts\python -c "from production import rig; rig.contact('marie', 'POSE').save(r'C:\path\to\scratch\POSE_mouths.png')"
```
`build` logs every pose: a box, or `-` and why. Then LOOK at the contact sheet of every new talking pose at full size: the mouth
must sit on the lips, follow the head tilt, and not cover a hand, a cup or a hair strand. Close-up mistakes look like a failure on
screen; check them all, not a sample.

Each new pose ends up in exactly one place (the test `tests/test_duo.py::test_every_marie_pose_either_talks_or_says_why_not`
enforces it):
| The pose | Put it in | Effect |
|---|---|---|
| calm mouth, matched right | nothing | talks |
| calm mouth, match missed (head turned) | `MANUAL`: `(box, left corner, right corner)` read by eye from a 3x gridded crop of `assets/rig/marie/<pose>.png` | talks, `manual: true` |
| mouth is part of the expression (shocked O, big laugh, sip, fingers at lips) | `DRAWN_MOUTH` | shown while she reacts, never while talking |
| mouth behind a hand / object | `HIDDEN_MOUTH` | never talks |
Add a dated comment saying why, rebuild, look again.

## The prof's new poses (assets/rig/prof)
- His 11 old poses (`assets/teacher2`) still go through `teacher2.compose`, unchanged, so dark-traits rebuilds identically.
- The new poses find his moustache by template match from the teacher2 idle sprite and get the same 9 drawn mouth tiles
  (`rig.build_prof`, `rig._prof_patch`, `assets/rig/prof/rig.json`). Rebuild after new prof stills:
  `.venv\Scripts\python -c "from production import rig; rig.build('prof')"`.
- The match score is NOT enough (open-mouth expressions score low even when the place is right). Look at every new pose LARGE
  (a 2x face crop with mouth `a`), not as thumbnails: three faults only show up close.
  | Fault seen close up | List in `production/rig.py` |
  |---|---|
  | a hand, glass, cup or finger at the mouth would be erased | `PROF_HIDDEN` |
  | the mouth is the expression (shout, laugh, sneeze, yawn, tongue) or a second mouth shows under the patch | `PROF_DRAWN` |
  | head turned or tilted: his own moustache tip shows beside the pasted one (double moustache) | `PROF_TURNED` |
  | the match missed but the face is frontal | `PROF_MANUAL`: pose -> moustache box read by eye |
- 2026-12-07: 50 of 75 talk, 7 hidden, 6 drawn, 12 turned. Tested by `tests/test_duo.py::test_every_new_prof_pose_either_talks_or_says_why_not`.
- **One library for the stage (`production/profpose.py`, 2026-12-08):**
  - `names()` lists all 81 drawable poses: 17 teacher2 + the 64 newer ones (2026-12-08: 44 of the 64 talk).
  - `info` / `img` / `talks` / `mouth` / `compose` serve both kinds. stage.py, eyes.py and duo.py only go through it.
  - Before this, the stage only knew the 17 teacher2 sprites, which is why the newer poses never showed.
  - Contact sheet of all 64 speaking with mouth `a`: `work/audit/prof64_talking.jpg` (green TALKS / yellow react-only, and whether a choreo rule can pick it).
- **Mouth blend (style >= 2, `profpose.BLEND`, set per render from the spec `"blend"`):** the pasted tile looked like a mask (a hard-edged box with its own line weight). `profpose.blend` instead:
  1. erases the pose's smile and the strip the moustache uncovers (harmonic fill from the skin around it)
  2. stretches the jaw down to the chin by 5.5 % of the moustache width x how open the mouth is
  3. pastes ONLY the drawn mouth from the tile (moustache hair and its teal outline cut away, ink matched to the pose's own ink), with a soft top
  4. puts the pose's OWN moustache back on top, lifted 3.2 % x how open
  - Style 1 keeps the plain paste, so dark-traits stays identical.
  - Check after changing it: the 2x face crops of a few poses in `a`, `o`, `ee`, `fv` (no teal fringe, no square tips, no double chin).

## Blinks and nods (style >= 2, `production/eyes.py`)
- Each eye box and the INSIDE of each glasses lens are read once on the idle pose (`eyes.SEED`, 4x gridded crop) and found on other
  poses by template match. The lid fills the lens above a smooth ink lash line, so no lash tip that touches the rim stays visible.
- Poses whose eyes are drawn shut, winking, squinting hard, stars, or where the lid patch would show over hair go in
  `eyes.NO_BLINK` (2026-12-07: prof 3, Marie 19). Check every new pose open / half / shut at 3x before it blinks.
- `blink_track`: a blink every 2.5-5 s, sometimes a double, 4 frames. The prof and Marie blink on different seeds.
- `nod_track` (niche_a2_long): a 7 px dip over 0.3 s at the start of every word of 7+ letters each of them says.

## Done means
- `rig.build` ran, every new talking pose was looked at on its contact sheet.
- `.venv\Scripts\python -m pytest -q tests/test_duo.py tests/test_assets.py` passes.
- `git status --short assets/teacher2` is empty.
