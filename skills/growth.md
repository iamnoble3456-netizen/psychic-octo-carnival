# Growth loop: how often to post and when to upgrade (weekly routine)

## The levels (config/schedule.json, `cli.py level` shows the active one)
| Level | Shorts | Long videos | Per week |
|---|---|---|---|
| **1 Steady (start)** | 1/day at 12:30 | Tue + Fri 18:00 | 7 + 2 |
| 2 Scale | 2/day (12:30, 18:30) | Tue + Fri | 14 + 2 |
| 3 Max | 2/day | Tue + Fri + Sun | 14 + 3 |
Hard ceilings in `caps` never change with the level: <=2 Shorts/day, <=1 long/day, <=3 uploads/day, >=6 h between same kind, 30-day clip reuse, Shorts never before their source episode. There is no level above 3: consistency beats volume.

## Content runway comes first
`cli.py status` / `cli.py doctor` show "content runway ~N days". Under 7 days, stop thinking about growth and make content: ingest (skills/run-pipeline.md A), prep, jokes, voice, render, qc. Rule of thumb: a Short uses ~3 clips (aim 35-45 s), an episode ~15 clips (`cli.py assemble --max-clips 15`). Level 1 needs about 30 new clips a week.

## Weekly routine (do it once a week, same day)
1. `cli.py metrics` pulls views/likes/comments (and average view % + subscribers if `cli.py auth --analytics` was done once; it also needs the YouTube Analytics API enabled in the Google Cloud project).
2. `cli.py report` writes `work/reports/week_<date>.md` and prints RECOMMENDATION: PROMOTE / DEMOTE / HOLD / INSUFFICIENT_DATA with reasons.
3. Tell the human the recommendation in plain words (numbers, best and worst videos, runway).
4. **Only if the human writes "approve" in chat:** `cli.py level N`, then `cli.py schedule --dry-run`, show it, then `cli.py ship` for new content. Never change the level, `levels` or `caps` yourself.
5. Use the report's "more of / less of" list: pick the winning animals and joke styles for the next batch (analyze/write skills), drop what died.

## Rules the evaluation follows (publish/growth.py, tuned after the first 2 weeks)
- Weeks 1-2: baseline, no changes. Needs >=7 Shorts in 14 days and posts older than 72 h.
- Promote after two qualifying weeks in a row: Shorts average view >=70 %, like rate >=3 %, comment rate >=0.2 %, >=30 % of posts beat the median by 1.5x, subscribers not falling.
- Demote after two weeks under 50 % average view with views down >30 %, or if the runway is under 7 days.
- One change at a time. Wait two weeks to judge it.
These thresholds are starting guesses, not facts about YouTube; adjust them in `publish/growth.py` only when the human asks, and add a test.
