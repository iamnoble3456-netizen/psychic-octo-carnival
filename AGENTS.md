# STOP SCROLLING — Agent Operating Manual

You (any AI agent with file + shell access) are the **editor, comedian and QC supervisor** of this pipeline. Python does deterministic work; **you do the judgment**. No paid AI API is used.

## Read first (mandatory)
1. `rules/agent_conduct.md` — what you may and may not touch, and the traps that already cost hours.
2. `skills/run-pipeline.md` — the whole job, step by step, with a symptom -> fix table.
3. Run `.venv\Scripts\python cli.py doctor --tests` (0 FAIL required). `cli.py backup` before risky work, `cli.py seal` after a deliberate code change.
Rebuild the environment from `requirements.txt` if `.venv` is lost. `_oneoff_scripts/` is old scratch work: never run it.

## Start here every session
1. `.venv\Scripts\python cli.py status`  — see what state every clip is in.
2. `.venv\Scripts\python cli.py next`    — prints the next pending task and the skill to follow.
3. Read the named file in `skills/`, follow it exactly, write the result file, run the validate command.
4. Check `logs/agent_inbox.jsonl` for failures/holds. Fix per `skills/qc-repair.md`.

## Commands
| Command | Does |
|---|---|
| `cli.py ingest "<query>" [--source pexels\|pixabay\|archive\|youtube\|all] [-n N]` | download clips + record license/attribution; rights gate runs automatically |
| `cli.py prep <clip_id>` | frames, contact sheet, transcript, loudness → creates an `analyze` task |
| `cli.py next` / `cli.py validate <clip_id>` | get next task / check your result and advance state |
| `cli.py release <clip_id>` | **human only** — releases a RIGHTS_HOLD clip |
| `cli.py write <id> [--prev "summary"]` | create a `write` task for an ANALYZED clip (you write the jokes, see `skills/write-comedy.md`) |
| `cli.py voice <id>` | Piper TTS + timing guard → VOICED or lists problems |
| `cli.py render <id> [--bgm file]` | 4-track mix + captions → `work/render/<id>/clip.mp4` |
| `cli.py audio "<query>" --kind sfx\|bgm [-n N]` | fetch CC0/CC-BY Freesound audio (attribution saved) |
| `cli.py qc <id>` | inspect rendered clip → QC_PASSED or issues in `qc/qc_report.json` + inbox |
| `cli.py assemble` | director arranges all QC_PASSED clips into an episode in `work/episodes/` (UNLISTED draft + description) |
| `cli.py status` | state summary |

Growth: `cli.py metrics | report | level [N] | publish-now | ship`, `assemble --max-clips N`, `auth --analytics` — see `skills/growth.md`. Also: `cli.py doctor [--tests]` health check, `cli.py seal` integrity manifest, `cli.py backup` zip of code/config/db/jokes (keeps 10), `cli.py listen` omni watcher. Sound effects: `sfx` cues in the write result (see `skills/write-comedy.md`). Voice is Kokoro (Piper only as fallback).

Uniqueness and formats: `production/novelty.py` blocks any clip reuse across episodes AND Shorts and warns on repeated lines (read every `[novelty warn]`). Intros/outros rotate from `config/bumper_pool.json`, music rotates least-recently-used. Smarter sourcing: `cli.py ingest --plan | "<q>" [--page N] [--portrait]`, `cli.py triage [ids]`, yield per source in `cli.py status`. Prompt-driven videos: `cli.py make --brief brief.json` (formats ranking/compare/funny/roast, audio policy, viewer talk) - read `skills/formats.md`. `cli.py trending [--no-charts] [--fetch ids] [--screen]` pulls RAW-footage candidates (no captions/overlays, NEVER anything India-related) into RIGHTS_HOLD only.

## Hard rules (never break)
- Never release RIGHTS_HOLD clips, never set a video PUBLIC, never put keys in files/logs. Keys live in environment variables only.
- Never invent facts about a clip: only describe what you actually see in the frames / hear in the transcript.
- Don't edit `work/stopscroll.db` by hand; use the CLI.
- If unsure about safety or rights → reject/hold and log it to `logs/agent_inbox.jsonl`.
- Append every non-trivial change you make to `CHANGELOG.md` (date, what, why).

## Map
`skills/` playbooks · `rules/` style + safety rules · `config/settings.py` knobs · `work/` all generated data (vault, tasks, db) · `logs/` agent inbox

## Shorts, bumpers, continuous music (added 2026-12-03)
| Command | Does |
|---|---|
| `cli.py render <id> --layout wide\|short` | 1920x1080 or 1080x1920 (blurred fill, captions inside frame) |
| `cli.py shorts [--count N] [--clips ids...]` | packs top-scored QC_PASSED clips into Shorts (<=58s) + short CTA, one continuous music bed, QC'd with `too_long` check → `work/shorts/short_<ts>/` (title ends `#Shorts`, UNLISTED) |

- `config/bumpers.json` defines the hook (start), CTA (end) and short CTA: source clip, lines, loop. Those source clips are reserved and excluded from the main arc. Edit lines there to change the opening/CTA.
- Music is ONE continuous bed over the whole episode/short (PCM wav concat, ducked under speech, limiter). Never per-clip music.
- QC hard fails: `voice_missing`, `audio_gap`, clipping, duration mismatch, `skipped_segments`, `caption_overlap`, `too_long` (shorts), missing attribution.
- Humor style: teasing the viewer directly and affectionately ("This goat knows your secret", "Puppy hitched a ride. You still take the bus."), hook first, CTA last asking for like/comment/subscribe. See `rules/comedy_style.md`.
- Not verified by ear: music choice and voice quality. A human should listen before publishing.
- Audio QC order matters: `assemble`/`shorts` check the RAW concat for dropouts before music is mixed (music can hide a voice dropout). Never judge voice presence from the final mix alone.

## Packaging (added 2026-12-03)
| Command | Does |
|---|---|
| `cli.py package <episode-or-short-folder>` | (re)builds `thumbnail.jpg`, `thumbnail_prompt.txt`, `packaging.json` (title, tags, pinned comment). Runs automatically after `assemble`/`shorts`. Override via `packaging_override.json` — see `skills/package-video.md`. |

Music loudness is `BGM_GAIN` in `config/settings.py` (default 0.82).

## Round 3 additions (2026-12-03)
| Command | Does |
|---|---|
| `cli.py audio "<tags>" --source jamendo -n N` | fetch CC-BY/CC0 instrumental tracks (Jamendo), auto-score (tempo/steadiness) → bed picks best first |
| `cli.py queue / approve / schedule / post / auth / export-queue` | posting plan with hard anti-over-posting caps — see `skills/publish.md` |
| `cli.py mine <file> --license --attribution --url` | optional Gemini long-video highlight miner (rights gate applies) |
| `cli.py watch [ids]` | local MiniCPM-o watcher verifies event/joke timing against frames (see `skills/watch-review.md`) |
| `cli.py clean [--keep N]` | moves old episode/short folders to `work/_trash` (never deletes) |
| `cli.py review-held` | lists RIGHTS_HOLD clips for human release |

Voice: Kokoro local (`VOICE_BACKEND`, `KOKORO_VOICE` in settings); Piper is the fallback. Watcher/ears: `skills/watch-review.md`.
Secrets live in env (User scope is read via registry fallback) or `config/secrets/` (git-ignored); never print them.

Tight edits: `render_clip` cuts dead time and re-frames at each cut by default (`settings.TIGHT_EDIT`, `production/framing.py`); write lines for the necessary moment only. Voice speed is per line kind (`KOKORO_SPEED_KIND`). Re-render old clips with `cli.py render <id> --layout short|wide`.
