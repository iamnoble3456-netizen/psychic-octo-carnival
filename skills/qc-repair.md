# Skill: qc-repair

Read `logs/agent_inbox.jsonl` (one JSON object per line: kind, message, clip_id…). For each unresolved item:
1. Reproduce: find the clip/task in `cli.py status` and `work/`.
2. Fix the **narrowest** thing: a prompt/rule file, a threshold in `config/settings.py`, or the specific clip's result.json. Prefer changing data over changing code.
3. Re-run only the affected stage; confirm the inbox item no longer reappears.
4. Append to `CHANGELOG.md`: date, item, fix, why.

Item kinds so far: `rights_hold` (report to human; never release). Later: timing overrun, caption overlap, black frames, clipping, duplicate, pacing.
