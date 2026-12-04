# Skill: watch & listen review (verify, don't trust)

Two independent checks run on every video. Models advise; deterministic code verifies; you decide.

## 1. Objective ears (automatic, free) — `qc/ears.py`
`assemble` / `shorts` transcribe the FINAL mix with local Whisper and compare each narrated line to the script (words missing from what was heard).
- `voice_unintelligible` (fail, >=65% of words missing): the line is buried/garbled/absent. Fix: shorten/re-voice the line, lower `BGM_GAIN`, or check the clip's ducking.
- `voice_unclear` (warn, >=35%): listen to it yourself if possible.
- Also on the raw join (before music): `raw_audio_dropout`; on the mix: `voice_missing`, `voice_quiet`, `audio_gap`.

## 2. Local watcher (MiniCPM-o 4.5 via Ollama, $0) - `cli.py watch [ids]`, `review/watcher.py`
For each clip it shows the model 6 frames (1 s apart, starting 2 s before the claimed time) and asks: in which frame does the claim FIRST become true? Claims = your analysed events and your setup/reaction joke lines (closings/CTAs are skipped).
- `shifted` (event): seen earlier/later than claimed by >1 s -> fix `events[].t` and re-anchor the line (the model's `seen_t` is a measured hint, confirm on frames).
- `early` (joke line): the line speaks >1 s BEFORE the action is visible -> move `start` later.
- `no` (event never seen): re-open the frames; the event may be wrong.
- `unclear` (subjective line) is not a failure.
Output: `work/watch/<id>.json`; problems also go to `logs/agent_inbox.jsonl` (`watcher_mismatch`). The model is a second opinion: confirm on frames, then edit result.json and re-run voice -> render -> qc. Real example: the goat clip's rear-up was at 68.5 s, not 66.5 s; the line was 2 s early.
- GPU is shared: it unloads at the end of each clip. Run it between render batches, not during NVENC renders.

## 3. Optional: Gemini long-video miner — `cli.py mine <file> --license … --attribution … --url …`
Finds <=15 s highlights in a multi-minute video and registers the cuts through the normal rights gate. YouTube-CC cuts stay `RIGHTS_HOLD`. Daily cap: `MINER_MAX_MIN_PER_DAY`. Key from env only.

## Human minute (still recommended before the first public release)
Play the episode at 0:00, ~1:00, mid, and the last minute; play one Short.

## 4. Omni watcher (video + AUDIO) - `cli.py listen [ids]`, `review/omni.py`
MiniCPM-o 4.5 in its own Python 3.12 env (`.venv-omni`, torch 2.8 cu128, transformers 4.51; model in `work/models/MiniCPM-o-4_5`, bf16 with a few GB spilled to CPU RAM; the GPTQ int4 route needs an unsupported safety-check override, so it is not used). It hears the clip's audio and returns sounds with times and comedy scores, cross-checked against measured loudness peaks. Used for sound-as-joke (see analyze-clip.md / write-comedy.md). Frames-only `cli.py watch` stays the fast timing check. Never run both at once (GPU memory).


### Omni watcher safety rules (learned the hard way)
- **It hallucinates sounds on silent audio.** 9 of the 13 clips with an audio track were digital silence (-91 dB); the model still reported "rooster crows" and "goat bleats". So `listen` first MEASURES the cut (`has_audio`: max level > -50 dB) and skips silent clips, then keeps only model sounds confirmed by a measured loudness rise (>= 6 dB over the clip's median within -0.4..+1.0 s). Everything else is listed as `dropped (not measurable)`.
- Loudness confirms that SOMETHING happened at that time, not WHAT it was. Treat the label as a hint: a joke may name the sound only if the label fits the animal/subject you can see.
- In this library only ~3 of 45 clips have real sound. For the rest, "sound as part of the joke" means ADDING sound design (Freesound CC0/CC-BY SFX: boing, record scratch, rimshot) synced to verified events - see the SFX note in `skills/write-comedy.md`.

