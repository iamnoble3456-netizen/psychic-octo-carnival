# Skill: NICHE A1 - "Myth or fact?" (the classroom teacher, serious)
Trigger: the human says "I need N niche a1". Run `python cli.py niche a1 --count N` (1-20). A variant of Niche A: the same teacher, chalkboard and two photos, but every video corrects things people believe about animals with a real, sourced fact. Review-only, like all niches: nothing is queued, approved or uploaded until the human says "approve".
Before sending: run the frame review on every video and look at both sheets (`skills/frame-review.md`).

## What it makes
Per video (about 40-57 s, 1080x1920, 30 fps): hook ("Three things you believe about animals are wrong.", teacher calm, no photos yet, plaque "3 MYTHS") -> per myth: the belief ("You think crocodiles are giant lizards.", photo A, plaque MYTH in red) -> the truth (plaque flips to FACT in green, card A grows, a low thud) -> the proof (photo B pops in, card B grows) -> a one-line takeaway -> the video's own one-line sign-off (title, ONE line with a COMMENT / SHARE / WATCH AGAIN pill or the bell, no subscribe ask, at most 5 s in all; see skills/niche-a.md "Sign-off"). Serious on purpose: slower voice (1.0-1.05, Niche A uses 1.1-1.2), no joke and no rimshot, no shock pose or speed lines, music at gain 0.2. Output folder `work/niche_a1/<date>/NN/`: `short.mp4`, `script.json`, `credits.txt`, `meta.json` (title, description WITH the sources, QC, notes), `contact.jpg`, `photos.jpg`, `img/`; `summary.md` lists the whole day.

## Where the facts come from (the rule that matters)
- ONLY `config/niche_a1_facts.json`. Every row is a claim a human checked against at least two https sources (`sources`, `checked: true`). Gemini is NOT used here: AI-written animal "facts" are exactly the myths this niche exists to correct. When the bank runs out, `make` stops with "fact bank exhausted" instead of inventing rows.
- Row = `a`, `b` (names <= 16), `qa`/`qb` (photo search words), `sa`/`sb` (framing `body`/`head`), `trait_a`/`trait_b` (what the photo should show, for the vision check), `belief` ("You ..."), `truth`, `proof` (each <= 70 chars and must caption cleanly), `sources`, `checked`, optional `note` (a caveat the human must read; it prints as `NOTE:` in the summary).
- Wording rules: claim only what the sources support. Prefer the safest true sentence ("Dogs and wolves share an extinct ancestor", not "dogs came from wolf X"). If scientists still disagree, say less and put the caveat in `note`. Never use a claim whose figures differ between sources (a shark-vs-deer style number comparison was rejected for that reason).
- To add a row: research it (two or more reputable sources: a university, museum, journal, encyclopaedia or a science news outlet quoting a study), write it, set `checked: true` only after reading them, run `pytest tests/test_niche_a1.py` (every row is validated), then look at its photos in the first build.
- Hooks (`{N}` = "Three", `{n}` = "three", the number of myths the video kept) and sign-offs (with a `takeaway` line each) live in `config/niches.json` under "a1" and rotate like Niche A's. Validation: `niche_a1.validate_hook`, `validate_cta`.

## Volume (a year of videos)
- The bank has 234 checked rows (2026-12-08: 119 + 115 new). `make` puts 3 rows in a video and never the same animal twice in one video. Simulated over 200 random orders, the bank always gave at least 77 full 3-myth videos: 3 a week for 26 weeks. A row comes back only 182 days after its last use, and never with a past partner (`production/cooldown.py`), so the second half of the year reuses the first half.
- The 115 rows added 2026-12-08 were checked against search-result text of the cited pages, not by opening every page. Rows with a caveat carry it in `note`; a human should skim them before their video goes out.
- Hooks and sign-offs: 12 of each, rotated so the same one is not used twice in a row. Keep at least 12 of each when editing; `tests/test_niche_a1.py` fails below that, and below 234 rows.
- To extend the bank: add rows the way the section above says, then build one video that uses them and look at `photos.jpg` (an animal with few good photos shows up as a `CHECK:` line or a skipped row). An animal may appear in at most 4 rows (the test enforces it).
- Before adding a row, search for the claim and take the sources from the pages you actually read. If the sources disagree, narrow the sentence and put the caveat in `note`.
- A row can still fail at build time if its animal has no good photo that day (the photo screen is strict about dark or washed-out shots); that row is skipped for the run and tried again next time.

## Photos
Same pipeline as Niche A (`niche_a.prepare_pair`: Pexels, caption screening, the local vision model, best-of-six, flagged `CHECK:` when the model could not confirm the animal). The vision model cannot reliably tell look-alike species apart, so ALWAYS look at `photos.jpg` before showing a video as final.

## After the run (always)
1. Read the printed summary. `FAILED` / `FAILED QC` videos: say so with the reason; they do not use up facts.
2. Send each `short.mp4` (and `contact.jpg`) to the human with: each myth and its fact, the sources, every `NOTE:` and `CHECK:` line, and what could not be verified (the voice and the music cannot be heard by the agent).
3. Nothing is queued or uploaded. After "approve" the normal `cli.py ship` / `publish-now` flow applies (read `skills/publish.md`). Put the sources in the YouTube description (it is already in `meta.json`).
4. Rebuild with the same facts after a code change: move the old day folder aside, `python cli.py niche a1 --reset`, then `python cli.py niche a1 --like work/niche_a1/<old day folder>`.
5. YouTube treats very repetitive template videos as low-value at channel level (July 2026 policy). Vary the facts, hooks and sign-offs; do not publish many A1 videos at once without the human deciding the cadence.
