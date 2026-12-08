# Skill: Frame review - look at the video before the human does
Trigger: EVERY video the app builds (any niche, Short or long, sample or batch), before you send it or say it is done.
Numbers (QC, tests) do not see a mouth on a cheek, a caption over a face or a still opening. Your eyes do.

## Run it
```
.venv\Scripts\python -m production.frame_review <video.mp4> [--out DIR]
```
It writes `review_hook.jpg` (0 to 3 s), `review_scenes.jpg` (a frame just after every picture change) and `review.json`, and
prints `WARN:` lines. Open BOTH sheets at full size with the Read tool. Zoom (crop) anything small: faces, mouths, hands, text.

## The hook (first 3 s): it decides if people stay
- Something must MOVE in the first second (the tool warns if 0 s and 1 s look almost the same). The teacher walking in counts. A
  board of text that sits still does not.
- A readable, big word or question must be on screen by 0.5 s. It should be the promise of the video, not the channel name.
- No black or empty first frame. YouTube can show frame 0 as the preview.

## Every scene frame: check each one
- Characters: mouth on the lips, eyes open or blinking on purpose, hands whole, no green fringe, feet on the floor, never cut by
  the frame edge unless on purpose.
- Text: spelled right, inside the safe area (Shorts: not under the right-side buttons or the bottom caption bar). Nothing covers a
  face, and no two text blocks overlap.
- Pictures: no watermark, logo, readable brand, celebrity or film still (A2 rule). Not too dark.
- Change: something new every 2-3 s (`WARN ... without a cut` is fine only when the camera or teacher is clearly moving).
- Diagrams and cards: they match what the voice says at that moment.

## What to do with a problem
Fix it in code or in the script and build again. Never send a video with a known problem and a note. If you can't fix it, tell
the human what and where (time in seconds) and show the frame.

## Done means
Both sheets read, every frame looked at, no open WARN without a reason. When you send the video, send the two sheets with it.
