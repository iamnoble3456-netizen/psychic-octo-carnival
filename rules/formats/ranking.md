# Format: ranking (Top-N countdown)
Used when the human asks for a ranking, "best/worst of", weekly or daily top list. Built with `cli.py make --brief brief.json` (`"format": "ranking"`).

- Order is a countdown: the lowest score first, `#1` last. The on-screen card (`#3  7/10`) is added by code; **say the rank and score out loud** too.
- Each clip gets 2-3 lines: (1) what we are watching, in one breath; (2) **why it is funny or not** (one plain sentence: the surprise, the timing, the face); (3) the rating, spoken: "Six out of ten. The goat tried."
- Talk to the viewer in every segment ("you", "would you have saved it?", "what is your score?"). Ask them to disagree in the comments at least once mid-video.
- Hook: name the list ("Worst to best: ten animals that judge you"). Last segment: a closing verdict in one sentence, then the CTA.
- Keep the clip's own laughter, animal and human sounds audible: lines go in the quiet gaps, never over a laugh. If a clip's sound is the joke, one short line before or after only.
- Scores: use the analysis `funny_score` or put your own in `brief.ranking.scores` (`{"<clip id>": 7.5}`). Never give the same score to more than two clips.
- No repeat of any phrase from earlier videos: `novelty.check` warns on repeats, fix every warning.
