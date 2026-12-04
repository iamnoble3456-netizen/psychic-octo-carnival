# House commentary voice (study of Ozzy Man Reviews + Daily Dose Of Internet)
Studied from public captions of recent videos (analysis in my own words; nothing is copied, no voice is cloned, no catchphrase is reused). Format name: `commentary`.

## What the Ozzy Man style actually is (measured: 175-215 words per minute, almost no dead air)
1. **Thesis opener.** The first sentence frames the whole video as a mock-serious claim ("Humans still can't get along with chairs"). One idea per video.
2. **Running commentary ON the action**, not before or after: short call-outs at the moment things happen ("Down he goes."), then a longer riff while the clip plays.
3. **Invented inner voice.** The narrator speaks as the subject: "He's like, ..." / "They're like, 'Get down, retreat to your holes.'" Animals get full fake dialogue and motives.
4. **Escalating tangents.** Take a detail and push it one absurd step further, then another ("a ball of eels... a new apex predator... that could be a horror movie").
5. **Fake authority + honesty gag.** Pretend facts, then undercut ("maybe 20% of this is factual, that's how the internet goes").
6. **Absurd comparisons and mock-official words** (a "chair execution facility", "accounts payable"). Specific nouns beat generic ones.
7. **Deadpan scoring** ("ten out of ten professionalism") and callbacks to an earlier gag ("always blame the chair").
8. **Volume contrast.** Quiet dry delivery, then a shouted peak on the impact. Let the clip's real sound play for a beat ("let's have a listen to the original audio"), then comment on it.
9. **Warm landing.** The last clip softens ("I'd be happy for this to be the place I bleed out" = affection under the insult), then music up and out.
10. **Transitions** are one line that bridges two clips by theme ("Enough about chairs. They also break down in the most annoying situation.").

## What Daily Dose Of Internet teaches about "funny" (measured: ~65 words per minute, curation does the work)
- Pick clips with a **clear setup in the first 3 seconds** and a **visible or audible payoff**. If you need a paragraph to explain it, drop it.
- Real sound is the joke more often than words: laughter, screams, a squeak. Leave those windows empty.
- A one-line caption setup ("He was trying to fix the hair dryer when he made a big mistake.") is enough; the reveal does the rest. Titles work as punchlines with an incongruity ("The Sun Deleted Her").
- Rhythm: strongest clips early and last; vary species, mood and length; never three of the same shape in a row.

## Our adaptation (STOP SCROLLING)
- **Roast the viewer every segment**: connect the animal to the viewer's life ("This goat commits to a plan. You can't pick a lunch place.") Affectionate, never about identity, looks, health or tragedy.
- **Clean language.** No swearing; keep it monetizable. Mild words only. Ozzy's accent, bleeps and signature phrases are NOT copied.
- **Density**: aim for 130-170 spoken words per minute during action. Per 12 s clip: 3-5 lines, 6-14 words each, with at least 1-2 s left open for the clip's own sound or a sound effect.
- **Length**: episodes must run **5 minutes or more** (`min_sec` 300). That means about 22-28 clips of 10-14 s each, plus hook and outro.
- **Own sound**: our SFX (`config/sfx.json`) at the punchline; our music bed under the voice, ducked. Never a copied sting.
- Structure per episode: hook (thesis) -> 3 rounds -> finale with a warm landing + CTA. One running gag introduced in round 1 and called back in round 3 and the finale.
- Direct viewer talk throughout: ask them to pick, score and argue in the comments.
- Never reuse a phrase from an earlier video (`novelty.check`).
