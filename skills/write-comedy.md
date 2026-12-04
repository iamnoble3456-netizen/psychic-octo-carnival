# Skill: write-comedy

**Input**: `work/tasks/pending/<id>_write/task.json` (analysis incl. events/best_cut/preserve windows, `previous_clips_summary`, `cut_length`). Read `rules/comedy_style.md`.
**Output**: `work/tasks/done/<id>_write/result.json`:
```json
{"clip_id": 1, "lines": [{"kind": "setup", "start": 0.4, "text": "..."}, {"kind": "reaction", "start": 9.9, "text": "..."}, {"kind": "closing", "start": 13.0, "text": "..."}]}
```
`start` = seconds from the **start of best_cut** (not the raw clip). Then run `cli.py voice <id>`.

## Rules
- 2–3 lines. Max 14 words each (guard enforces). Setup before the beat, reaction right after the punchline event, optional closing button.
- A line must finish ≥0.15s before the next line and must **not overlap a preserve_audio_window**. Rough speed: ~2.8 words/sec.
- Joke about what's visible in the clip's events; never invent. Affectionate, not mean. Use `previous_clips_summary` for at most one callback.
- If `voice` prints TIMING PROBLEMS: shorten the line or move `start`, rerun. Don't change the guard.
- Result must be valid JSON. After `voice` prints OK → VOICED, run `cli.py render <id>`, then check a frame with captions (extract with ffmpeg and look at it) and the loudness (should be ≈ -16 LUFS).

## Anchoring (added after episode 1 review)
Reaction lines must start 0.2-0.5s AFTER a verified event time (relative to best_cut start), never before it. If a line would say something about an action, that action must be in `analysis.events` with confidence >= 0.8. Otherwise write a line about the constant scene.

## House style (current)
- Tease the viewer directly and affectionately: animal does X, then 'you ...' ("Puppy hitched a ride. You still take the bus."). Never about identity or appearance.
- Episodes: hook first (bumpers.json), closing line of some clips can ask for a comment ("Comment if you'd ride the rooster."), mid-roll comment prompt about every 8-10 clips, CTA last (like / comment which animal you are / subscribe).
- Shorts: one punchy roast per clip, short CTA at the end.

## Sound-as-joke patterns (use when `listen` found a sound with comedy >= 6)
1. **Setup, silence, sound:** narrator sets up ("He has something to say.") then goes silent through the preserved window; the clip's own sound is the punchline. Optional 1-3 word button after the sound ("Rude.").
2. **Sound callback:** narrate AFTER the sound ("That's the noise you make when you see the bill.").
3. **Sound-first cold open (Shorts):** start the Short on the sound; the narration arrives on the beat after it.
Rules: never overlap a preserved window (voice.py rejects it); a line may reference a sound only if `listen` marked it `OK`; keep lines <= 16 words; do not describe the sound ("goat screams") - react to it.


## Added sound design (for silent stock clips)
Most stock clips are silent. A well-timed SFX can be the punchline: fetch CC0/CC-BY with `cli.py audio "<boing|record scratch|rimshot|sad trombone>" --kind sfx`, then anchor it to a VERIFIED event time (watcher `seen_t`/frames). Status: BUILT. Add `"sfx": [{"name": "boing", "t": 6.8}]` to the clip's write result (t = seconds into the CUT, from a verified event). Names live in `config/sfx.json` (boing, boing_twang, rimshot). `voice` validates every cue (inside the cut, not inside a spoken line, >=2 s apart, max 3 per clip) and reports rejects to the agent inbox; `render` mixes accepted cues at a measured -20 dB level plus `gain_db`. Use effects sparingly: one well-placed cue beats three.

