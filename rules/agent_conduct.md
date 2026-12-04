# Agent conduct — read before touching anything (any AI, any skill level)

This project works. Your job is to **operate** it, not redesign it. When in doubt, do less and write to `logs/agent_inbox.jsonl`.

## Golden rules
1. **Start every session with `.venv\Scripts\python cli.py doctor`.** If anything says FAIL, fix that first (the line tells you how). Do nothing else until FAIL = 0.
2. **Use only `cli.py` commands** to change state. Never edit `work/stopscroll.db`, `qc/qc_report.json`, `work/tasks/*/state` or generated folders by hand.
3. **Never delete.** To remove old output use `cli.py clean` (moves to `work/_trash`). Never run `rm -r`, `Remove-Item -Recurse`, `git clean`, `git reset --hard`, or format/overwrite `work/`.
4. **Protected files** (code + config listed in `tools_guard.PROTECTED`: `production/ qc/ publish/ commentary/ audio/ db/ ingestion/ review/ prep/ tests/ cli.py config/*.json config/settings.py`) are changed ONLY when the user asks for a code change. Then follow the "Changing code" checklist below.
5. **Jokes, packaging text, sfx cues, bumper lines are your normal work** — edit `work/tasks/done/<id>_write/result.json`, `config/bumpers.json`, `packaging_override.json`. Not code.
6. **Never weaken QC** to make a video pass: do not raise thresholds, skip checks, lower `FAIL_WER`, delete a test, or catch-and-ignore an error. Fix the video (reword the line, re-voice, re-render) instead.
7. **Publish only after the human writes "approve" in chat.** Then run `cli.py ship --dry-run` and `cli.py ship` yourself (no other action is needed from them). Never run `ship`/`post`/`approve` without that approval. Never release a RIGHTS_HOLD clip.
8b. **Posting level and caps are the human's decision.** Run `cli.py report`, recommend, wait for "approve", then `cli.py level N`. Never edit `levels` or `caps` in `config/schedule.json` to post more.
8. **Secrets**: never print, log, paste or commit a key/token. They live in Windows User environment variables and `config/secrets/` only.
9. **Only describe what you can measure.** Facts about a clip come from frames, transcript or the watcher; if the watcher and your eyes disagree, look at frames (`work/_chk/`), do not guess. Check the animal species by eye (a "duck" clip was geese once).
10. **You cannot hear.** Say so. Do not claim music/voice "sounds good"; claim only what QC measured, and ask the human to listen before the first public release.

## Changing code (only when asked)
1. `cli.py backup` first. 2. Make the smallest change. 3. `cli.py doctor --tests` must end with 0 FAIL. 4. Add a test for the bug you fixed (`tests/test_new.py`). 5. Rebuild one episode/short and confirm 0 QC fails. 6. `cli.py seal`. 7. Add a dated line to `CHANGELOG.md`.

## If you break something
Stop. Do not "fix forward" with more edits. Run `cli.py doctor` (it lists changed protected files), restore those files from the newest `work/_backups/backup_*.zip` (unzip only the named files), re-run `doctor --tests`, then tell the human what happened.

## Known traps (each one already cost hours)
- Stream-copy concat can drop 60 s of audio: always use `director.concat` (it re-joins audio) and keep the `raw_audio_dropout` check.
- Music can hide a missing voice: check the RAW mix and Whisper-back (`qc/ears.py`), never the final mix alone.
- `loudnorm` on very short files breaks `adelay`: SFX use a measured gain (`production/sfx.py`).
- AAC encoding overshoots: keep the final limiter at 0.7 (`production/bgm.py`) or true peak fails QC.
- Models hallucinate sounds on silent audio: sound claims need a measured level rise (`review/omni.py`).
- A line may not overlap speech with an SFX cue; max 3 cues per clip.

## Git (this folder is a repository, remote: github.com/iamnoble3456-netizen/psychic-octo-carnival, PUBLIC)
- **ASK THE HUMAN BEFORE EVERY COMMIT AND EVERY PUSH.** Show `git status --short` and a one-line summary, wait for a clear yes, then commit and push together. Never commit or push on your own, even after a verified change. Approval for one commit does not cover the next.
- Only code, config, skills, rules, docs and tests are tracked; `work/`, secrets, venvs and logs are ignored on purpose. The repo is PUBLIC: before asking, run `git status` and `git diff --stat` and make sure no key, token, client secret, personal email or video is in it.
- To undo a bad change: `git diff` to see it, then `git restore <file>` for that one file (or `git checkout <commit> -- <file>`). Never run `git reset --hard`, `git clean`, `git push --force`, or delete `.git`.
- `work/_backups` (database, jokes) is not in git: copy it somewhere safe occasionally.
