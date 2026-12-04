# Run the whole pipeline (step by step for any agent)

Rule: one step at a time, read the output, stop on any error. Commands run from `D:\short youtube`; use `.venv\Scripts\python cli.py ...`.
Read `rules/agent_conduct.md` first.

## 0. Before anything
1. `cli.py doctor --tests` -> must show 0 FAIL (WARN is fine; YouTube login is only needed for posting).
2. `cli.py backup` (safe to run any time).

## A. Get clips (only if the library is short)
`cli.py ingest "cute duck" --source all -n 5` -> clips land as RIGHTS_VERIFIED, or RIGHTS_HOLD (human decides; you never release).
`cli.py status` shows each clip's state.

## B. Per clip: look, write, voice, render, check (the agent's judgment work)
For each clip that is RIGHTS_VERIFIED:
1. `cli.py prep <id>` -> frames + transcript. Then `cli.py next` prints the task and the skill. Follow `skills/analyze-clip.md`: LOOK at the frames, write `result.json` (summary, best_cut, events with times, safety). Species must match what you see. `cli.py validate <id>`.
2. `cli.py write <id>` -> follow `skills/write-comedy.md` and `rules/comedy_style.md`: 2-3 lines, each <= 8 words, teasing the viewer; add `sfx` cues only where the clip has a verified event and a gap with no speech. `cli.py validate <id>`.
3. `cli.py voice <id>` -> if it lists TIMING PROBLEMS, reword/shorten the line or move the start time in `result.json`, run `voice` again. Repeat until `OK -> VOICED`.
4. `cli.py render <id>` then `cli.py qc <id>` -> must print `QC_PASSED`. If not, read `skills/qc-repair.md`.
5. Optional second opinion: `cli.py watch <id>` (frames vs. jokes). "early"/"shifted" on a SETUP line is usually fine; check the frames before changing anything.

## C. Build outputs
- Long episode: `cli.py assemble` -> `work/episodes/ep_<ts>/` with `episode.mp4`, `thumbnail.jpg`, `thumbnail_prompt.txt`, `description.txt`, `packaging.json`. Must end with `fails=0`. `warns` are OK; read them.
- Shorts: `cli.py shorts --count 3` -> `work/shorts/short_<ts>/`, each `fails=0`.
- `cli.py clean --keep 3` to tidy old folders.

## D. Publish (human in the loop)
1. `cli.py queue add <folder>` (queue shows DRAFT). 2. The HUMAN listens/watches, then says approve. 3. `cli.py approve <id>`. 4. `cli.py schedule --dry-run`, show the human, then `cli.py schedule`. 5. First time only: human runs `cli.py auth` (browser login). 6. `cli.py post --dry-run`, show, then `cli.py post` on the human's yes. If YouTube refuses (private-lock), use `cli.py export-queue` for manual upload. Details: `skills/publish.md`.
The scheduler's caps (1 long/day, 3 uploads/day, 6 h gap, 30-day clip reuse) are hard limits. Never edit `config/schedule.json` to post more without the human asking.

## E. After any change you made
`cli.py doctor --tests`; if you changed protected files on purpose, `cli.py seal`, then ASK the human before any `git commit`/push (see rules/agent_conduct.md); add a dated line to `CHANGELOG.md`.

## Quick problem table
| Symptom | Do |
|---|---|
| `voice_missing` / `voice_quiet` | reword that line, `voice`, `render`, `qc` again |
| `voice_unintelligible` | reword (shorter, plainer words); do NOT lower the threshold |
| `raw_audio_dropout`, `audio_gap` | a clip's audio is broken: re-render that clip; if it repeats, stop and tell the human |
| `clipping` | do not change code; re-run once; if it repeats tell the human (limiter is in `production/bgm.py`) |
| `too_long` (short) | `shorts --count` picks fewer clips; or shorten lines |
| `skipped_segments` | a segment file is missing: re-render the clip, then `assemble` again |
| anything unfamiliar | stop, write it to `logs/agent_inbox.jsonl`, tell the human |
