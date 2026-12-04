# Skill: turn a chat request into a video (formats and briefs)
Default: no request = the `roast` format (`cli.py assemble`, `cli.py shorts`). Use a brief only when the human asks for something specific.

1. Read the request (examples: "weekly ranking of the funniest animals", "compare cats vs dogs", "keep the original laughing sounds, no music", "play lofi in the background").
2. Pick a format from `config/formats.json`: `roast` | `ranking` | `compare` | `funny`. Read its rules file (`rules/formats/<name>.md`). **Viewer talk is mandatory** in every format.
3. Write `brief.json` (anywhere, e.g. the scratchpad):
   ```json
   {"format": "ranking", "clips": [12, 15, 30], "max_clips": 8, "title": "optional, may use {n}",
    "hook_lines": [{"kind":"setup","start":0.3,"text":"..."}, {"kind":"reaction","start":3.0,"text":"..."}],
    "cta_lines": null,
    "audio": {"original": "keep", "orig_db": 0, "music": "low", "music_tracks": ["lofi"]},
    "ranking": {"scores": {"12": 7.5}}}
   ```
   - `audio.original`: `keep` (clip's own sound prominent, light ducking) or `duck` (default comedy mix).
   - `audio.music`: `default` | `low` | `none`. `none` turns quiet stretches into a QC warning instead of a fail: use it only when the clips carry real sound (stock clips are usually silent: use `low`).
   - `audio.music_tracks`: file-name words of tracks already in `work/audio/bgm`. For a requested vibe fetch first: `cli.py audio "lofi chill" --kind bgm --source jamendo -n 5`, then name it here.
   - `hook_lines` / `cta_lines` are optional per-video lines; without them the bumper pool rotates automatically.
4. Prepare the clips as usual (analysis + comedy lines per `skills/write-comedy.md`, then voice/render/qc). For ranking, write the spoken rating and the "why".
5. `cli.py make --brief brief.json`. Read the output: fails must be 0, read every `[novelty warn]` and fix repeats, spot-check frames.
6. Nothing is uploaded until the human writes "approve" (`cli.py ship`).

## Trending / forgotten-viral sources
`cli.py trending [--regions US GB ...] [--no-charts]` lists raw-footage candidates (India is banned; edited/captioned-looking titles are dropped; add `--any` only if the human asks) (read-only, no download). `cli.py trending --fetch <video id> ...` downloads chosen ones into **RIGHTS_HOLD**. Trim each to a 3-5 s peak in the analysis step. Held clips cannot ship: only the human runs `cli.py release <id>` after judging the risk (Content ID, strikes, reused-content demonetization). Never release a hold yourself.
