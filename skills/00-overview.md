# Overview & Roadmap

Clip lifecycle (state in SQLite):
`DISCOVERED → RIGHTS_VERIFIED | RIGHTS_HOLD → ANALYZED → SCORED → SCRIPTED → VOICED → RENDERED → QC_PASSED → EPISODE_ASSEMBLED` (or `REJECTED`)

Who does what:
- **Code**: ingest, rights gate, frames/transcript, TTS, FFmpeg, QC measurements.
- **You (agent)**: analyze clips, write jokes, judge quality, repair failures.

Task protocol: code writes `work/tasks/pending/<id>_<type>/` (task.json, frames, schema.json). You write `work/tasks/done/<id>_<type>/result.json` matching the schema, then run the validate command. Never skip validation.

Implemented: ingest (Pexels, Pixabay, Internet Archive, YouTube CC), rights gate, prep, analyze, write, Piper voice + timing guard, FFmpeg mixer + captions.
Also implemented: Freesound BGM/SFX, QC inspector, episode director. Roadmap (not yet built): YouTube upload (UNLISTED). When a stage is missing, say so; don't improvise outside the pipeline.

Related: `analyze-clip.md`, `rights-and-safety.md`, `qc-repair.md`, `rules/`.
- Packaging (thumbnail/title/tags): see package-video.md

- Round 3: see watch-review.md (ears + watcher + miner) and publish.md (queue/approve/schedule/upload).
