"""Central settings. Keys come from environment variables only (never written to disk)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
VAULT = WORK / "vault"          # downloaded / pre-cleared clips
INBOX = WORK / "inbox"          # creator submissions dropped here
TASKS_PENDING = WORK / "tasks" / "pending"
TASKS_DONE = WORK / "tasks" / "done"
LOGS = ROOT / "logs"
DB_PATH = WORK / "stopscroll.db"
AGENT_INBOX = LOGS / "agent_inbox.jsonl"

KEYS = {
    "pexels": "PEXELS_API_KEY",
    "pixabay": "PIXABAY_API_KEY",
    "freesound": "FREESOUND_API_KEY",
    "youtube": "YOUTUBE_API_KEY",
    "coverr": "COVERR_API_KEY",
    "europeana": "EUROPEANA_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "jamendo": "JAMENDO_CLIENT_ID",
    "viggle": "VIGGLE_API_KEY",        # optional: only `cli.py assets make` uses it, never a video build
}


def key(name: str) -> str | None:
    """Env var first; on Windows fall back to the persisted User-scope variable (sessions started before it was set)."""
    var = KEYS[name]
    v = os.environ.get(var)
    if v:
        return v
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return winreg.QueryValueEx(k, var)[0] or None
    except Exception:
        return None


# Clip limits
MIN_CLIP_SEC = 5
MAX_CLIP_SEC = 120
MAX_DOWNLOAD_MB = 150

# Daily download caps per source (politeness / quota)
DAILY_CAPS = {"archive": 30, "pexels": 40, "pixabay": 40, "youtube": 80, "coverr": 20}

# Episode targets
EPISODE_MIN_SEC = 180   # long-form just needs to clearly be a long video; length is not a priority
EPISODE_MAX_SEC = 3600

# Licenses that may proceed automatically. Anything else -> RIGHTS_HOLD.
AUTO_OK_LICENSES = {"pexels", "pixabay", "cc0", "publicdomain", "cc-by", "owned", "creator-consent", "coverr"}
# Always held for a human release (user accepted yt-dlp risk; still gated)
HOLD_LICENSES = {"youtube-cc-by", "unknown"}

STATES = [
    "DISCOVERED", "RIGHTS_HOLD", "RIGHTS_VERIFIED", "ANALYZED", "SCORED",
    "SCRIPTED", "VOICED", "RENDERED", "QC_PASSED", "EPISODE_ASSEMBLED", "REJECTED",
]

# Shorts: vertical 1080x1920, hard cap in seconds (YouTube Shorts allows up to 3 min; we keep them punchy)
SHORT_MAX_SEC = 58

# Music bed gain under speech (linear). 0.65 was +~4 dB over the old 0.3 baseline; 0.82 is +~6 dB. Default for ALL future videos.
BGM_GAIN = 0.82
# NO background music in ANY video (the human, 2026-12-19: "no bgm", all niches): bgm.make_bed writes silence and credits no
# track, so every builder mixes voice + sound effects only, through the same loudness finish.
NO_MUSIC = True

# Voice backend: "kokoro" (local, natural) or "piper" (fallback)
VOICE_BACKEND = "kokoro"
KOKORO_VOICE = "am_michael"   # others to audition: am_puck (playful), bm_george (dry British), am_liam
KOKORO_SPEED = 1.1
KOKORO_SPEED_KIND = {"setup": 1.18, "reaction": 1.24, "closing": 1.04}   # quick set-ups, slower closer so the punchline lands
TIGHT_EDIT = True   # render_clip cuts dead time and changes framing at every cut (production/framing.py)
# Gemini long-video miner caps
GEMINI_MODEL = "gemini-3.8-flash"
MINER_MAX_MIN_PER_DAY = 60

# Local watcher (Ollama model tag)
WATCHER_MODEL = "openbmb/minicpm-o4.5"
