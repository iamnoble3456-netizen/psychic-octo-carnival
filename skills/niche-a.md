# Skill: NICHE A - "What's the difference?" with the classroom teacher
Trigger: the human says "I need N niche a" (for example "5 niche a"). Run `python cli.py niche a --count N` (1-20). Nothing else is needed.
Before sending: run the frame review on every video and look at both sheets (`skills/frame-review.md`).
Teacher v2 in every Short (A, A1, A2; approved 2026-12-08): the long videos' full-body prof (9 drawn mouths timed by Rhubarb, blinks, a nod
on long words, `point` -> `point_up` so he reaches the cards, colour finish), `teacher.draw2`, `diffshort.TEACHER_V2 = True`. The old
2-mouth waist-up teacher (`teacher.draw`) is still there: `build_v2(..., teacher_v2=False)` uses it.

## What it makes
Per video (about 45-57 s, 1080x1920, 30 fps): hook (teacher in shock, speed lines) -> 3 pairs of look-alike animals (each: "This is an A", "This is a B", "So what's the difference?", fact A, fact B with "While ...", a joke with a rimshot) -> school bell -> the video's own sign-off with the teacher waving (see "Sign-off" below). Art and motion: `production/teacher.py`, `production/identity.py`, `production/diffshort.py` (`build_v2`). Output folder `work/niche_a/<date>/NN/`: `short.mp4`, `script.json`, `credits.txt`, `meta.json` (suggested title, description with photo credits, QC), `contact.jpg` (1 frame / 3 s), `img/`. `work/niche_a/<date>/summary.md` lists the whole day.

## Where the content comes from
- Pair bank `config/niche_a_pairs.json` (curated: a, b, fact_a, fact_b "While ...", joke, qa/qb photo search words). Rules (`niche_a.validate_pair`): fact <= 64 chars, joke <= 60, names <= 16, fits two clean caption lines, fact_b starts with "While ", no off-brand words. Only TRUE, visible traits. To add pairs, add rows and run `pytest tests/test_niche_a.py` (every bank row is validated).
- When fewer unused pairs are left than needed, Gemini TEXT writes more (`generate_pairs`; validated the same way, marked `source: gemini`, flagged `AI-written facts: check them before posting`). Image generation is not used.
- Photos: Pexels photos API, captions screened (no people/toys/drawings/the other animal), then the local vision model (`review.watcher.ask`) rejects wrong animal, text/watermark/person and animals that are small in the frame. Up to 6 candidates per animal are scored (`photo_score`) and the BEST one is used, not the first. The main factor is FRAMING: each bank row says whether the trait shows in a `body` shot (tails, humps, wings: the whole animal must be in view) or a `head` shot (`sa`/`sb`: snout, ears, beard); framing matches +4. Then: model saw the trait +2/+1; minus for black-and-white -3, a crowd -3, a cluttered view (fence, saddle, other animals) -2, a dark photo -4. (Close-ups looked good to the model but hid the humps, the bison's hump and the beaver's tail.) A photo the model could not confirm, or a black-and-white one, is still used but flagged `CHECK`: look at it (`photos.jpg` shows every animal with its label).
- Dedupe: `work/niche_a/used.json` (pairs, photo ids, hooks, sign-offs) is written only for videos that pass QC. `cli.py niche a --reset` clears it. Hooks and sign-offs rotate (`config/niches.json`); one is not repeated until half the pool has passed.

## Sign-off (the call to action)
Every video ends with its own CTA, picked from `ctas` in `config/niches.json` (12 now, rotated like the hooks, recorded in `meta.json` and `summary.md` as "end call"). A CTA = `title` (chalk headline on the board, <= 16 chars, e.g. HOMEWORK TIME!), `lines` (2-3 spoken lines, each `[text, icon]`) and optional `keys` (words lit yellow). Shape: a beat, a concrete ask (comment a score, share with a friend, watch again, comment the pair you want next), then the subscribe ask (last line, icon `subscribe`, always). Icons: `bell` (the swinging school bell), `comment`, `share`, `replay`, `subscribe` (a pill that pops onto the board and pulses). Lines may use `{a}` `{b}` (names of the last pair kept) and `{n}` (pairs kept, as a word). `niche_a.validate_cta` checks title/line length, icons, tokens, off-brand words, that the last line subscribes, and that every line still fits two caption lines with every bank animal name; `pytest tests/test_niche_a.py` validates the whole list. To add one, add an entry and run the tests. Keep the asks honest (no made-up statistics, no promises the channel cannot keep). `build_v2(cta=...)` re-writes the lines if pairs are dropped to fit the length.

## Look and sound
While a fact is spoken its card grows and the other dims; photos push in slowly; the audio is fitted to about -14 LUFS (`loudness.fit`, true peak near -1.5). To rebuild an earlier run with the same pairs after a code change: `python cli.py niche a --reset` then `python cli.py niche a --like work/niche_a/<old day folder>` (move the old folder aside first so numbering restarts).

## After the run (always)
1. Read the printed summary. `FAILED` or `FAILED QC` videos: say so, show the reason, do not hide them; they do not consume pairs.
2. Send each `short.mp4` (and `contact.jpg`) to the human; list every `CHECK:` line.
3. Nothing is queued, approved or uploaded. Only the human says "approve", then the normal `cli.py ship` / `publish-now` flow applies (read `skills/publish.md`).
4. QC must show 0 fails and <= 58 s. A voice-unclear fail is usually a hard animal name; change the wording in the bank row.

## Adding another niche
Add an entry to `config/niches.json` (`builder` = a module with `make(count)` returning `{"date", "videos", "summary"}`), a skill file, an AGENTS.md line and tests. Keep it review-only.
