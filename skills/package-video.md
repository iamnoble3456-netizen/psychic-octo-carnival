# Skill: package a video (thumbnail + title + metadata)

Runs automatically at the end of `cli.py assemble` and `cli.py shorts`. Output in the video folder:
`thumbnail.jpg` (1280x720 episode / 1080x1920 Short), `thumbnail_prompt.txt` (for generating a custom image elsewhere),
`packaging.json` (title, tags, pinned comment, hook, category, privacy=UNLISTED), and the pinned comment + tags are appended to `description.txt`.

## Your job (agent) = judgment on top of the defaults
1. Open `thumbnail.jpg` and read `packaging.json`. Ask: would YOU click it? Does the text match the animal shown? Is the title honest (no fake claims, <=100 chars)?
2. To improve anything, write `packaging_override.json` in the same folder, then run `cli.py package <folder>`:
   - `title`: curiosity + teasing, honest. Good: "43 Animals Roast You for 8 Minutes (Try Not to Laugh)". Bad: clickbait that the video doesn't deliver.
   - `thumb_text`: 2-6 words, teases the viewer ("THIS GOAT KNOWS YOUR SECRET").
   - `thumb_clip`: clip id whose frame should be shown (must match the text; default = hook clip for episodes, funniest clip for Shorts).
   - `tags`, `pinned_comment`, `hook`, `thumb_prompt_extra` (extra words for the image prompt).
3. Thumbnails only use frames of the licensed clips in the video (rights unchanged). Never use a frame from a RIGHTS_HOLD clip.
4. Never set privacy to PUBLIC. A human publishes.

## Checks before handing over
- Text readable on a phone-size thumbnail, face not covered, text matches the image.
- Title <= 100 chars; Shorts title ends with #Shorts.
- Pinned comment asks for a comment (which animal are you?) — post it first after upload.

## Channel identity (title + thumbnail must say what the channel IS)
Brand lives in `config/channel.json` (name, badge, pitch, title suffixes, colors, hashtags). Every thumbnail gets the red STOP SCROLLING plate + yellow "ANIMALS ROAST YOU" strip; every title carries the channel promise ("Animals Roasting YOU | STOP SCROLLING"); every description opens with the channel pitch. Change the brand in that one file. When you override a title/thumb_text, keep the three things a stranger must get in 2 seconds: (1) animals, (2) they roast YOU, (3) channel name.
