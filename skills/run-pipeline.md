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

## D. Publish (the human only says "approve" in chat; you do the rest)
1. Tell the human what is ready (episode title + shorts, QC results) and ask for approval. Do nothing until they write "approve" (or "approved"/"yes post it") in chat.
2. On approval run `cli.py ship --dry-run` (shows the planned calendar, changes nothing), then `cli.py ship`. It queues, approves, schedules within the caps, and uploads each video as PRIVATE with a scheduled public time, plus the thumbnail. Report each result (id, time) back to the human.
3. If it says "YouTube login missing": the human runs `cli.py auth` once (browser sign-in), then you re-run `ship`.
4. If YouTube refuses the upload (private-lock/quota), run `cli.py export-queue` and give the human the checklist. Details: `skills/publish.md`.
Never ship without that chat approval, never change `config/schedule.json` caps to post more, never release a RIGHTS_HOLD clip.

## D2. Weekly growth check
Once a week follow `skills/growth.md` (`cli.py metrics`, `cli.py report`, tell the human, level change only on "approve").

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
