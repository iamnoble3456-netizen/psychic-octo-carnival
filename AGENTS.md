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
   Before sending ANY video to the human: `python -m production.frame_review <video>` and look at both sheets (`skills/frame-review.md`).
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

**Niches (named video types).** When the human says "I need N niche a" (any count, e.g. "5 niche a"), run `python cli.py niche a --count N`, then read the summary it prints (`work/niche_a/<date>/summary.md`), send the videos (and `contact.jpg`) to the human and list every `CHECK:` line (photos the vision model could not confirm, AI-written facts). Niche A = the "What's the difference?" Short with the classroom teacher: 3 pairs per video, hook, bell, sign-off, under 58 s; every video has its own hook AND its own sign-off call to action (`ctas` in `config/niches.json`, rotated like the hooks). It only builds review videos in `work/niche_a/<date>/NN/` and NEVER queues, schedules or publishes; the human watches, then says "approve". Other niches are added later as entries in `config/niches.json` with their own builder; `cli.py niche list` shows them; `cli.py niche a --reset` forgets used pairs. Read `skills/niche-a.md` before touching it. Niche A1 ("I need N niche a1" -> `python cli.py niche a1 --count N`) = the same teacher and board, serious "Myth or fact?": 3 things people believe about animals, each corrected with a fact from `config/niche_a1_facts.json` (every row checked against 2+ sources, listed in `meta.json` and the description; NEVER AI-written, the bank can run out and then `make` says so). Slower voice, no jokes, calm poses, MYTH/FACT plaque. Output `work/niche_a1/<date>/NN/`; send the human each myth, its fact, the sources and every `NOTE:`/`CHECK:` line. The bank holds 119 checked rows (3 myths per video = 39 full videos, 3 a week for 3 months; no animal appears twice in one video) with 12 hooks and 12 sign-offs. Read `skills/niche-a1.md` before touching it. Niche A2 ("I need N niche a2" -> `python cli.py niche a2 --count N`) = the same teacher, "What's the difference?" for PSYCHOLOGY words (psychopath/sociopath, envy/jealousy, introvert/antisocial ...): the reference-Short format (`"format": "ref"` in `config/niches.json`, copied from https://youtube.com/shorts/lUpsVOM0UxI on 2026-12-18): 7 pairs, about 64 s (max_sec 68), no hook, no joke, no sign-off; per pair "This is a X." / "This is a Y." / "So what's the difference?" / ONE plain sentence from `config/niche_a2_one.json` split at ", while" so card A is enlarged for its half and card B pops up for the other. Each card is a flat cartoon of a famous fictional character drawn locally by Z-Image Turbo (Apache 2.0) through the running ComfyUI from the character's `look` in `config/niche_a2_characters.json` (`production/a2_gen.py`, vision-checked by `screen_character`), else a trait drawing, else a Pexels photo; never show film stills or celebrity photos, and never use FLUX dev models (non-commercial licence). Pairs come only from `config/niche_a2_pairs.json` (30 rows, every definition read from 2+ sites: APA Dictionary, Cambridge, NHS, NIMH, WHO ...), characters only from `config/niche_a2_characters.json` (a real person may never be tied to a clinical word). Output `work/niche_a2/<date>/NN/` with sources, a pinned comment and category Education in meta.json. Long-form: "build the a2 long video <key>" -> `python cli.py niche a2 --long <key>` renders `config/niche_a2_long/<key>.json` (a script the agent writes from pages it read: every fact line carries its source index; first: `dark-traits`) into an 8-13 min 16:9 review video in `work/niche_a2_long/<date>/<key>/` (video, thumbnail, chapters + sources in meta.json); send it with every source and CHECK line. The long-form uses teacher v2 (the human's full-body Nano Banana sheets in `assets/identity/v2/`, 9-mouth lip-sync from the spoken words, a code-drawn stick that points at the item being said, walking to the side being discussed), everyday "you've seen this" scenes (`ex`), a picture change every 2-3 s (QC `static_run`) and the expressive Chatterbox voice with per-line `emotion`/`act` (Kokoro fallback). Long-form scripts may add short `duo` bits with Dr. Marie Curie-ous (`production/duo.py`: call / visit / cameo / takeover / duo_outro, max 10 % of the runtime). Every character pose and move comes from the asset library (`config/pose_catalog.json`, `python cli.py assets ...`, read `skills/assets.md`; a sheet the human sends: `skills/sheet-review.md`; writing a sheet prompt: `skills/nano-banana-prompts.md`; making a pose talk: `skills/talking-rig.md`): made once by a free local or optional API provider, kept in the repo, never fetched at build time. Every vision question in the app tries Gemini first, then the local model (`review/vision.py`). Read `skills/niche-a2.md` before touching either. Niche B ("I need N niche b" -> `python cli.py niche b --count N`) = Dr. Marie Curie-ous as the MAIN host (not a sidekick pop-in): "Money myths" corrected with real, sourced facts from `config/niche_b_facts.json` (every row checked against 2+ government/consumer sources: IRS, CFPB, FTC, HUD, SEC; listed in meta.json and the description; NEVER AI-written; education only - every description carries "Not financial advice"). 3 myths per video, MYTH/FACT plaque, slower voice, no jokes. Marie speaks every line with her Chatterbox/bf_emma voice (`production/marie_host.py` via `diffshort.build_v2(host="marie")`). Photos use the A2 concept-scene screen. Output `work/niche_b/<date>/NN/`; send the human each myth, its fact, the sources and every `NOTE:`/`CHECK:` line. Read `skills/niche-b.md` before touching it. There is no Niche C yet.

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

**Standing rules for EVERY video, every niche (the human, 2026-12-19):**
- **4K only.** Each builder renders and checks at 1080p, then `production/uhd.py` writes the upload copy at 4K (2160x3840 Shorts, 3840x2160 long-form; `short_4k.mp4`, `episode_4k.mp4`, `<title> 4K.mp4`, `video_4k.mp4`). Upload the 4K file; `publish/youtube.py` refuses a folder without it. A new builder must call `uhd.upload_copy` on its final video.
- **No background music.** `NO_MUSIC = True` in `config/settings.py`: `bgm.make_bed` returns silence and credits no track, so every video is voice + sound effects only. Do not turn it back on unless the human asks.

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

"What's the difference?" Shorts: `production/diffshort.py` (`build_v2`) builds a review-only video in work/review/<name>/ (never queued) with licensed photos (Pexels, credits.txt), a hook, a roast line per pair and a sign-off. The channel identity is the Einstein-style teacher on a classroom chalkboard: art supplied by the user in `assets/identity/` (sheet, board, bell), cut by `production/identity.py` into `assets/teacher/*.png`, `assets/classroom_bg.png`, `assets/bell.png` (rerun `python -m production.identity` after replacing a source). `production/teacher.py`: 6 poses (idle, point, shrug, explain, shock, wave); sprites are cut at 3x by `production/identity.py` and sharpened once with a local Real-ESRGAN anime ONNX model (`production/upscaler.py`, `assets/models/RealESR-AnimeVideo-x4v3.onnx`, size + SHA-256 gated, CPU onnxruntime, never committed; without it a Lanczos + sharpen fallback is used); the open-mouth sprite is the closed sprite plus a mouth/jaw patch (`rig.json` box, feathered seam, collar `despeckle`) so only the mouth changes while he talks; mouth sprites driven by voice loudness, speed-line reactions, "?" bubble; motion (`teacher.motion`): 0.45 s entrance from behind the desk with an overshoot, a punch-in on every pose change (bigger on shock), 1.2 % breathing, a small hop while he walks, a voice-level bob and a soft contact shadow; the outro is a school bell (`school_bell` in config/sfx.json, cc0) then the video's own sign-off (CTA): a chalk headline (e.g. HOMEWORK TIME!, FINAL EXAM!) and three spoken lines, a beat, an ask (COMMENT / SHARE / WATCH AGAIN pill) and the SUBSCRIBE pill (`diffshort.fill_cta`, `_outro_art`; {a} {b} {n} in a line become the last pair's names and the pair count; the classic "say present... detention" sign-off is `DEFAULT_CTA`) Cards: the photo being talked about grows by 25 % (downwards) while the other dims and the caption drops (`focus_of`/`focus_weights`), photos push in slowly; final audio is fitted to about -14 LUFS with a -2 dB limiter ceiling (`production/loudness.py`, called by `build_v2`). Poses: the teacher walks toward the card he points at (`teacher_x`), the sign-off holds the clean `wave` pose, centred, after the bell (there is no chibi pose any more); captions are at most 2 balanced lines (`caption_plan`/`layout`, no orphan words); slot B shows a dashed "?" frame until its photo appears. The outro is always reserved in the length budget; pairs are dropped from the end. Scripts that call it need an `if __name__ == "__main__"` guard (Windows multiprocessing).

Tight edits: `render_clip` cuts dead time and re-frames at each cut by default (`settings.TIGHT_EDIT`, `production/framing.py`); write lines for the necessary moment only. Voice speed is per line kind (`KOKORO_SPEED_KIND`). Re-render old clips with `cli.py render <id> --layout short|wide`.
