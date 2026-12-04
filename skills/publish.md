# Skill: publishing plan (queue, approve, schedule, upload)

States: `DRAFT -> APPROVED (human) -> SCHEDULED -> POSTED` (`FAILED` on error). Videos upload PRIVATE with `publishAt`; YouTube flips them public at the slot. Nothing is scheduled without `cli.py approve`.

| Command | Does |
|---|---|
| `cli.py queue add <folder>` / `cli.py queue` | add a QC-passed, packaged episode/short folder; list the queue |
| `cli.py approve <id>...` | **human** approval gate |
| `cli.py schedule [--dry-run]` | assign the earliest allowed slot to each APPROVED post |
| `cli.py auth` | one-time browser consent (token in `config/secrets/`, never shown) |
| `cli.py post [--ahead 7] [--dry-run]` | upload posts whose slot is within N days (private + publishAt + thumbnail) |
| `cli.py export-queue` | fallback checklists for manual scheduling in YouTube Studio |

## Cadence & anti-over-posting (HARD caps in `config/schedule.json`)
Long: Tue + Fri 18:00. Shorts: 1/day at 12:30 (max 2). Max 1 long/day, 3 uploads/day, >=6 h between same kind, >=24 h lead, 28-day horizon, no clip reuse within 30 days, a Short is never scheduled before the episode that contains its clips. To post more or less, edit the numbers deliberately and run the tests.

## Notes
- Preflight blocks: title >100 chars, description >5000 bytes, tags >500 chars, missing files.
- Pinned comment: posted by a human (pinning is not available through the API).
- If uploads come back locked private/unavailable for an unaudited API project, use `export-queue` and schedule in Studio.
- Never upload clips that are RIGHTS_HOLD; the director only uses RIGHTS_VERIFIED clips.
