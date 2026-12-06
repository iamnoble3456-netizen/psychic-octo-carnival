"""Vision questions, Gemini first, local model as fallback (the human's rule, 2026-12-06).
`ask(images_b64, prompt)` sends jpg/png images (base64) + a prompt that asks for JSON to Gemini (settings.GEMINI_MODEL).
On no key, an error, a quota or a non-JSON answer it falls back to the local Ollama watcher model.
The answer dict carries `_model` ("gemini:<name>" or "local:<name>") so callers and meta.json can say who looked."""
import base64
import json
import time
from datetime import date

from config import settings as S

USAGE = S.WORK / "vision_usage.json"
MAX_CALLS_PER_DAY = 1500        # a soft guard; Gemini's own quota errors also fall back to local
RETRIES = 3
TRANSIENT = ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "DEADLINE")
BACKUP_MODELS = ("gemini-3.5-flash", "gemini-2.5-flash")   # tried in turn when the main model is busy
TIMEOUT_MS = 30_000             # a hung request must not stall a build: give up and try the next model / local


def _calls_today() -> int:
    try:
        d = json.loads(USAGE.read_text(encoding="utf-8"))
        return d.get(str(date.today()), 0)
    except Exception:
        return 0


def _bump():
    try:
        d = json.loads(USAGE.read_text(encoding="utf-8")) if USAGE.exists() else {}
    except Exception:
        d = {}
    d[str(date.today())] = d.get(str(date.today()), 0) + 1
    USAGE.parent.mkdir(parents=True, exist_ok=True)
    USAGE.write_text(json.dumps(d), encoding="utf-8")


def _mime(b: bytes) -> str:
    return "image/png" if b[:8] == b"\x89PNG\r\n\x1a\n" else "image/webp" if b[8:12] == b"WEBP" else "image/jpeg"


def _parse(txt: str) -> dict | None:
    txt = (txt or "").strip()
    if txt.startswith("```"):
        txt = txt.strip("`").split("\n", 1)[-1]
    try:
        v = json.loads(txt)
    except Exception:
        a, b = txt.find("{"), txt.rfind("}")
        if a < 0 or b <= a:
            return None
        try:
            v = json.loads(txt[a:b + 1])
        except Exception:
            return None
    return v if isinstance(v, dict) else None


BUDGET_SEC = 60                 # total Gemini time for one question (all models), then local
BREAK_AFTER = 3                 # this many Gemini misses in a row ...
BREAK_SEC = 600                 # ... and Gemini is skipped for 10 minutes (a busy day must not stall a build), then tried again
_state = {"misses": 0, "skip_until": 0.0}


def gemini(images: list[str], prompt: str, model: str | None = None) -> dict | None:
    """Gemini vision: the main model, then the backups, within BUDGET_SEC. None when none answers with JSON."""
    if time.time() < _state["skip_until"]:
        return None
    t0 = time.time()
    for m in ([model] if model else [S.GEMINI_MODEL, *BACKUP_MODELS]):
        if time.time() - t0 > BUDGET_SEC:
            break
        v = _gemini_one(images, prompt, m, deadline=t0 + BUDGET_SEC)
        if v is not None:
            _state["misses"] = 0
            return v
    _state["misses"] += 1
    if _state["misses"] >= BREAK_AFTER:
        _state["skip_until"], _state["misses"] = time.time() + BREAK_SEC, 0
    return None


def _gemini_one(images: list[str], prompt: str, model: str, deadline: float | None = None) -> dict | None:
    k = S.key("gemini")
    if not k or _calls_today() >= MAX_CALLS_PER_DAY:
        return None
    try:
        from google import genai
        from google.genai import types
    except Exception:
        return None
    parts = [types.Part.from_bytes(data=(b := base64.b64decode(im)), mime_type=_mime(b)) for im in images] + [prompt]
    client = genai.Client(api_key=k, http_options=types.HttpOptions(timeout=TIMEOUT_MS))
    for attempt in range(RETRIES):
        if deadline and time.time() > deadline:
            return None
        try:
            r = client.models.generate_content(model=model, contents=parts,
                                               config={"response_mime_type": "application/json", "temperature": 0.1})
            _bump()
            v = _parse(r.text)
            if v is None:
                return None
            v["_model"] = "gemini:" + model
            return v
        except Exception as e:
            if attempt == RETRIES - 1 or not any(c in str(e) for c in TRANSIENT):   # a timeout moves on to the next model
                return None
            time.sleep(3 * (attempt + 1))
    return None


def ask(images: list[str], prompt: str, keep: str = "10m", local=None) -> dict:
    """Gemini first; `local(images, prompt, keep)` (default: the Ollama watcher) when Gemini gives nothing."""
    v = gemini(images, prompt)
    if v is not None:
        return v
    if local is None:
        from review import watcher
        local = watcher.ask_local
    v = local(images, prompt, keep)
    if isinstance(v, dict):
        v.setdefault("_model", "local:" + S.WATCHER_MODEL)
    return v
