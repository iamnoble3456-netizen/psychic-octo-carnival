# Skill: analyze-clip

**Input**: `work/tasks/pending/<id>_analyze/` — `contact_sheet.jpg` (4x3 grid, timestamps burned in), `frames/`, `transcript.txt` (local Whisper, may be empty), `task.json` (duration, loudness peaks), `schema.json`.
**Output**: `work/tasks/done/<id>_analyze/result.json` (path is in task.json → `write_result_to`). Then run `cli.py validate <id>`.

## Steps
1. View `contact_sheet.jpg` first, then individual frames near anything interesting. Read the transcript.
2. Describe only what you see/hear. Timestamps come from the burned-in times (frame k ≈ (k-1)*frame_interval_sec).
3. Fill every field in schema.json:
   - `summary`: 1–2 sentences, concrete.
   - `category`: animal | fail | reaction | stock-gag | archival | other.
   - `events`: 3–8 beats with `t` (sec) and `confidence` 0–1. Include the **punchline moment**.
   - `funny_score` 0–10: surprise + clarity + visual quality + audio. 7+ = lead candidate, ≤4 = filler/skip. Be stingy.
   - `safety`: `ok:false` + flags if injury, danger, humiliation of a real person, identifiable minors, watermark/third-party logo (see `rules/safety_rules.md`).
   - `preserve_audio_windows`: `[start,end]` pairs where the original audio is the joke (screams, crashes, speech punchlines, loud peaks from task.json). Empty list is fine for silent clips.
   - `best_cut`: the funniest 10–25 s (or whole clip if shorter). Start just before setup, end just after the reaction.
4. Write valid JSON (no comments). Run validate; fix any listed errors.

## Timing must be measured, not guessed (lesson from episode 1)
Never place an event time by assuming where it falls in the clip. `task.json` has `motion_peaks` (visual action spikes) and `loudness_peaks`; use them as hints only. Before writing any joke tied to an action (yawn, flop, tumble...), extract frames at <=1.5s spacing around it (`ffmpeg -ss T -frames:v 1`) and look. If the action isn't visible, don't joke about it; joke about what is constantly visible.
Trim `best_cut` to the 8-12s that contains the action. Drop clips that are static for most of their length.
Vertical clips are rendered over a blurred fill; captions are large, bottom-center.

## Checklist
- [ ] Every claim is visible in a frame or transcript line
- [ ] Punchline is inside `best_cut`
- [ ] Safety judged honestly (when in doubt, `ok:false`)
- [ ] Validate printed `OK -> ANALYZED`

## Sound can BE the joke (audio-aware analysis)
Run `cli.py listen <id>` (omni watcher, video + audio) before writing jokes. It lists sounds with times and a 0-10 comedy rating, and marks each `OK` when a measured loudness peak confirms it (`?` = model-only, treat as a hint).
- Sound with `comedy >= 6` and `OK`: add its time span (about t-0.3 to t+1.2, cut-relative -> absolute) to `preserve_audio_windows` so narration never talks over it.
- Put the sound in `events[]` as its own event ("goat bleats", t=...) so the writer can anchor to it.
- A funny sound that is quiet or buried: do NOT promise it in a joke; the QC ears check cannot rescue a sound that is not there.

