# Skill: NICHE B - "Money myths" (Dr. Marie Curie-ous as MAIN host)
Trigger: the human says "I need N niche b". Run `python cli.py niche b --count N` (1-20). Money myths corrected with real, sourced facts; Marie hosts every line (not a sidekick pop-in). High CPM + long-form potential. Review-only, like all niches: nothing is queued, approved or uploaded until the human says "approve".
Before sending: run the frame review on every video and look at both sheets (`skills/frame-review.md`).

## What it makes
Per video (about 40-57 s, 1080x1920, 30 fps): hook ("Three money myths you still believe.", Marie calm on stage, photos already on frame 0, plaque "3 MYTHS") -> per myth: the belief ("You think paying the minimum keeps you out of trouble.", photo A, plaque MYTH in red) -> the truth (plaque flips to FACT in green, card A grows, a low thud) -> the proof (photo B pops in, card B grows) -> a one-line takeaway -> the video's own one-line sign-off (title, ONE line with a COMMENT / SHARE / WATCH AGAIN pill or the bell, no subscribe ask, at most 5 s in all). Serious on purpose: slower voice (1.0-1.05), no joke and no rimshot, NO background music (gain 0). Output folder `work/niche_b/<date>/NN/`: `short.mp4`, `script.json`, `credits.txt`, `meta.json` (title, description WITH the sources + "Not financial advice.", QC, notes, `host: "marie"`), `contact.jpg`, `photos.jpg`, `img/`; `summary.md` lists the whole day.

## Marie is the MAIN host
- `production/marie_host.py`: full-height Marie on the bottom edge of the Short (same motion language as the teacher: entrance, punch, breathing, hop, voice bob, nod). Poses from `assets/rig/marie/` (67 catalog ids); timeline hints left/right map to her `point` pose with mirroring.
- `diffshort.build_v2(..., host="marie")`: every line is voiced with her Chatterbox/bf_emma voice (`_marie_voice`), poses follow `choreo.marie_line`, the brief pop/tag sidekick is off, and she lip-syncs via `rig.compose("marie", pose, vis)` (same 9 Preston-Blair mouths as the teacher).
- Do NOT pass `marie="pop"` / `marie="tag"` when `host="marie"`: she is already on stage for the whole video.

## Where the facts come from (the rule that matters)
- ONLY `config/niche_b_facts.json`. Every row is a claim a human checked against at least two https sources (`sources`, `checked: true`). Prefer government / consumer sources: IRS, CFPB, FTC, HUD, SEC, Federal Reserve. Gemini is NOT used here: AI-written money "facts" are exactly the myths this niche exists to correct. When the bank runs out, `make` stops with "fact bank exhausted" instead of inventing rows.
- Row = `a`, `b` (names <= 16), `qa`/`qb` (photo search words), `sa`/`sb` (framing `body`/`head`), `trait_a`/`trait_b` (what the photo should show), `belief` ("You ..."), `truth`, `proof` (each <= 70 chars and must caption cleanly), `sources`, `checked`, optional `note` (a caveat the human must read; it prints as `NOTE:` in the summary).
- Wording rules: claim only what the sources support. Prefer the safest true sentence. Never give personalised financial advice; education only - every description carries "Not financial advice. Education only; check the sources yourself." If sources disagree, say less and put the caveat in `note`.
- To add a row: research it (two or more reputable sources: a government site, consumer bureau, or a regulator), write it, set `checked: true` only after reading them, run `pytest tests/test_niche_b.py` (every row is validated), then look at its photos in the first build.
- Hooks (`{N}` = "Three", `{n}` = "three", the number of myths the video kept) and sign-offs (with a `takeaway` line each) live in `config/niches.json` under "b" and rotate like A1's. Validation: `niche_b.validate_hook`, `validate_cta`.

## Volume
- The bank starts with 16 checked rows (3 myths per video). A row comes back only 182 days after its last use, and never with a past partner (`production/cooldown.py`). Keep at least 12 of each when editing; `tests/test_niche_b.py` fails below that, and below 12 rows.
- To extend the bank: add rows the way the section above says, then build one video that uses them and look at `photos.jpg` (a concept with few good photos shows up as a `CHECK:` line or a skipped row). No topic appears twice in one video.
- Before adding a row, search for the claim and take the sources from the pages you actually read. If the sources disagree, narrow the sentence and put the caveat in `note`.

## Photos
Concept scenes (credit cards, cash, houses, budgets), not animals: `niche_b.prepare_pair` uses `niche_a2.fetch_scene` / `screen_photo` (fits the word, no text/watermark/logo/celebrity/staged gesture). ALWAYS look at `photos.jpg` before showing a video as final.

## After the run (always)
1. Read the printed summary. `FAILED` / `FAILED QC` videos: say so with the reason; they do not use up facts.
2. Send each `short.mp4` (and `contact.jpg`) to the human with: each myth and its fact, the sources, every `NOTE:` and `CHECK:` line, and what could not be verified (the voice and the music cannot be heard by the agent).
3. Nothing is queued or uploaded. After "approve" the normal `cli.py ship` / `publish-now` flow applies (read `skills/publish.md`). Put the sources and the "Not financial advice" disclaimer in the YouTube description (both are already in `meta.json`).
4. Rebuild with the same facts after a code change: move the old day folder aside, `python cli.py niche b --reset`, then rebuild.
5. YouTube treats very repetitive template videos as low-value at channel level (July 2026 policy). Vary the facts, hooks and sign-offs; do not publish many B videos at once without the human deciding the cadence.
