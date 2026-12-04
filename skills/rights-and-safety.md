# Skill: rights-and-safety

States: `RIGHTS_VERIFIED` (auto) vs `RIGHTS_HOLD` (needs a human).

Auto-approved licenses: Pexels, Pixabay, Coverr, CC0, public domain, owned, creator-consent submissions. Internet Archive items are accepted only for PD / CC0 / CC-BY (NC and ND are filtered out).
**Always held**: YouTube CC-BY clips (uploaders sometimes mislabel others' content as CC) and anything with unknown license or missing attribution.

## When you see a RIGHTS_HOLD in the inbox
1. Open the clip URL in the inbox entry; check the uploader owns the content (original footage, not a TV/movie rip, no third-party watermark/music).
2. Report your finding to the user. **You do not release it** — only the human runs `cli.py release <id>`.

## Attribution
Every used clip's `attribution` string goes into the episode description. CC-BY requires it. Freesound audio too.

## Never use
NC / ND licensed material, clips with visible watermarks/logos of other channels, content showing injury, danger to children/animals, or humiliation of identifiable people.
