# Character asset library (poses, actions, mouths)

The app is meant to build thousands of videos, so every picture and move a character could need is listed ONCE, made once, and kept in
the repo for good. Video builders only read local files; no build ever calls an outside service.

## The catalog: `config/pose_catalog.json`
- One entry per asset: `id`, `kind` (`still` / `action` / `mouth`), `uses` (which scene types or duo bits use it), `fallback` (what to
  draw when it is missing), `make` (how to make it: from the character sheet, from an action at a time `at`, or an `act` sentence that
  becomes the motion prompt), optional `chars` (character-only items), `standing: false` for bent poses (never cut from a single picture).
- Characters: `prof` (Prof Brainstein; legacy art in `assets/teacher2/`) and `marie` (Dr. Marie Curie-ous, 0.95 of his height).
- Fallback chains end at the roots `idle` / `mouth_rest`, so a missing drawing never breaks a build. Scripts may only use catalog ids;
  the long-form validator rejects anything else (`catalog.check_ids`).
- Add a pose: add an entry, run `python cli.py assets check` ("catalog OK"), then make it.

## Commands (`python cli.py assets ...`)
- `status [char]`: what exists, what is approved, what is missing.
- `providers`: which makers are usable right now.
- `prompts`: write the sheet pages `assets/identity/sheets/<ID>.md` + README list + reference pictures.
- `make <char> <id> [--provider p]`: make an action or still (first usable provider, free ones first) and import it.
- `import`: import everything dropped in `assets/inbox/<char>/<id>.(png|mp4)` (+ optional `.json` with notes).
- `derive <char>`: cut stills from baked actions (`make.from = action`).
- `sheets [char]`: slice the character sheets listed in the catalog (whole sheet upscaled on its green before keying).
- `sheet <char>`: contact sheet for the human's approval; `approve <char> <ids> [--revoke]`.

## Sheets: how new art is made (`config/sheets.json`)
Step by step: reviewing and importing a sheet = `skills/sheet-review.md`; writing its prompt = `skills/nano-banana-prompts.md`;
lip-sync for new poses = `skills/talking-rig.md`. This section is the reference.
- All art comes from the human's Nano Banana sheets: ONE row of 3-5 full-body figures on flat green, 16:9, 4K (2K if 4K is not
  offered, never 1K), each figure >= 900 px tall (the prof is 790 px on screen). Old sheets were too small (prof ~280 px, Marie ~190 px) and looked soft.
- `python cli.py assets prompts` writes one page per sheet, `assets/identity/sheets/<ID>.md` (what to attach, settings, the sheet's
  own prompt, what to check, where to save), the list `assets/identity/sheets/README.md`, and the reference pictures
  (`assets/identity/sheets/ref_<char>.png`). The human makes them one at a time. The human saves results as `assets/inbox/sheets/<ID>.png`.
- Sheets marked `sequence` are the key frames of one movement (walk, phone pick-up, drink, bow, stumble...): played like a
  flip-book, each drawing held a few frames with small moves in between. No video model is used (Wan was tried and removed
  2026-12-07: the result looked like a photo barely moving, not animation).
- Check every incoming sheet 100% against its spec, figure by figure: count and order, every detail of each description, same
  face/clothes/proportions as the reference, sharp, clean green, no logos, nothing green on the figures (green is keyed out). Never
  accept a near miss or rename a figure to fit what was drawn: set the sheet's `status` to `redo: <what was wrong>` (shown on its
  page and in the README) and fix the prompt. Accepted: `status: done`.
- A redo where some figures came out right: `python cli.py assets take <ID> --file assets/inbox/sheets/redo/<ID>_vN.png --only a,b`
  imports just those figures (record which take each came from in the sheet's `takes`). Good poses from a rejected take can stay
  as bonus poses (`kept`).
- A figure that is still wrong is NOT made again on its own sheet (each try costs the human a credit): note it in its sheet's
  `missing` (`{"<figure id>": {"why": "what was wrong", "add": "optional extra words"}}`, status `redo: ...`). Its own page then
  says "Do not make this sheet again" and the README lists it under "Noted for the combined redo". A noted figure must read on its
  own (no "figure 1"; `assets prompts` refuses it). When the human has sent ALL the sheets, `python cli.py assets redo` freezes the
  noted figures (not the ones marked `"later": true`) into combined sheets numbered after the highest R id so far
  (`config/redo_batches.json`, at most 5 figures each, fewest sheets, one sheet's
  figures kept together, each figure with its own view words). The human saves them as `assets/inbox/sheets/redo/R<n>.png`;
  `assets take R<n> --only a,b` imports the good ones back under their own ids and marks them made (the last one sets the sheet
  `done`). Figures still wrong get a new note and the next `assets redo`.
- In an animation every pair of figures must differ (outline IoU <= 0.93), including 1 vs 3 of a walk (they swap legs and arms).
- HOW THE HUMAN MAKES THEM: Nano Banana Pro inside Viggle, pasting the prompt text ONLY (no attached picture), and every try
  costs, so each prompt must work in one go:
  - the character is described in words (`chars.<char>.identity`, checked against the real drawings: the prof is bald on top,
    thick dark-brown glasses, two-button jacket); never "the attached picture";
  - no quoted speech (the model writes it as text: "Hello!" on M08); no "generate again" tips;
  - nothing green and nothing see-through (glass/water/lenses are solid cartoon shapes), or it is keyed out;
  - poses that mirror each other (walk/run strides, dance) are told apart by what is VISIBLE in the picture: which sleeve crosses
    the front of the body, whether a hand sticks out behind, which way the face points, the LEFT/RIGHT side of the picture.
    "Her left leg" / "the other leg" failed four times in a row (M06 figure 3).

## Providers (`production/assets/providers/`, order in `config/asset_providers.json`)
1. `inbox`: any file anyone drops in (`assets/inbox/<char>/<id>.(png|mp4)`).
2. `viggle_api`: Viggle REST, only when the human has set `VIGGLE_API_KEY` (never in the repo). Gate (2026-12-06): keeps the look
   but stretches the chunky big-head build into realistic proportions, so it is not used for the library.

## Importer (`production/assets/importer.py`)
Green key -> keep the figure (drop specks) -> despill the edge -> re-ink -> polish -> ONE scale for the whole clip to the character's
height -> feet on the baseline. Actions: lossless `frames.webp` + `meta.json` in `assets/actions/<char>/<id>/`; stills `<id>.png` +
`<id>.json` (size, feet, source) in `assets/rig/<char>/`; raw files kept in `assets/raw/`.

## Mouths (`production/rig.py`)
- prof: his drawn mouth chart on the moustache (`production/teacher2.py`, unchanged).
- marie: mouths drawn by code in her sheet's style; the mouth is found in every pose by template match from the idle seed
  (`assets/rig/marie/rig.json`). Rebuild after new Marie stills: `python -c "from production import rig; rig.build('marie')"`, then look
  at `rig.contact('marie')`.
