"""Rights & safety gate. Auto-pass only clips with a recorded, permissive license + attribution."""
from config import settings as S
from db import store


def evaluate(clip) -> tuple[str, str]:
    """Return (state, reason)."""
    lic = (clip["license"] or "unknown").lower()
    if not clip["attribution"] and lic not in {"pexels", "pixabay", "owned", "coverr"}:
        return "RIGHTS_HOLD", "missing attribution record"
    if lic in S.HOLD_LICENSES:
        return "RIGHTS_HOLD", f"license '{lic}' requires human review (see skills/rights-and-safety.md)"
    if lic in S.AUTO_OK_LICENSES:
        return "RIGHTS_VERIFIED", f"license '{lic}' auto-approved"
    return "RIGHTS_HOLD", f"unrecognized license '{lic}'"


def run(c, clip_id: int) -> str:
    clip = c.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
    state, reason = evaluate(clip)
    store.set_state(c, clip_id, state, reason)
    if state == "RIGHTS_HOLD":
        store.agent_inbox("rights_hold", reason, clip_id=clip_id, title=clip["title"], url=clip["url"])
    return state
