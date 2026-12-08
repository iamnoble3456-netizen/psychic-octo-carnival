"""Expressive voice for the long-form (the human, 2026-12-06: "the voice have emotion and action").
Chatterbox (MIT, Resemble AI) runs in its own Pinokio venv through tools/chatterbox_runner.py; the model loads once per batch.
- Voice identity: the reference clip is the channel's Kokoro am_michael voice reading a neutral paragraph (cached in work/voices/),
  so the long-form keeps the channel's voice, now with feeling.
- Per line: `emotion` (calm / curious / serious / excited / surprised / warm) -> exaggeration + cfg_weight; optional `act`
  ([laugh] / [chuckle] / [sigh]) makes the line use Chatterbox-Turbo, which performs those tags.
- Safety: every take is heard by Whisper; a take that does not say the line is re-rolled with a new seed (up to TRIES), then the line
  falls back to Kokoro. The engine used is reported per line."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from config import settings as S

VENV_PY = Path(r"C:\pinokio\api\chatterbox-tts-pinokio\app\env\Scripts\python.exe")
RUNNER = S.ROOT / "tools" / "chatterbox_runner.py"
REF = S.WORK / "voices" / "ref_am_michael.wav"
REF_TEXT = ("Welcome back to class. Today we are going to look at a few words that people mix up all the time. "
            "Some of them sound alike, some of them sound scary, and most of them are used the wrong way on the internet. "
            "So grab a seat, and let's take them one at a time.")
EMOTIONS = {  # emotion -> (exaggeration, cfg_weight): more exaggeration = more feeling; lower cfg = slower, more deliberate delivery
    "calm": (0.40, 0.50), "curious": (0.55, 0.45), "serious": (0.45, 0.55), "excited": (0.75, 0.35),
    "surprised": (0.80, 0.35), "warm": (0.60, 0.45),
}
DEFAULT = (0.50, 0.50)
ACTS = ("[laugh]", "[chuckle]", "[sigh]")
TRIES = 3
MAX_TAGS_PER_30S = 1
VERSION = "cb2"                        # bump to re-voice everything
MAX_WPM = 150                          # Chatterbox runs ~180 wpm; long explainers sit at 123-133 (TED-Ed, Sprouts): slow takes to this
MIN_TEMPO = 0.78


def available() -> bool:
    return VENV_PY.exists() and RUNNER.exists()


def params(emotion: str | None) -> tuple[float, float]:
    return EMOTIONS.get(emotion or "", DEFAULT)


def text_for(line: dict) -> str:
    act = line.get("act")
    return f"{act} {line['say']}" if act in ACTS else line["say"]


def validate_tags(lines: list[dict], wpm: float = 140) -> list[str]:
    """Only the known tags, and at most MAX_TAGS_PER_30S per 30 s of speech."""
    bad = [f"unknown act {l['act']!r}" for l in lines if l.get("act") and l["act"] not in ACTS]
    bad += [f"unknown emotion {l['emotion']!r}" for l in lines if l.get("emotion") and l["emotion"] not in EMOTIONS]
    secs = sum(len(l["say"].split()) for l in lines) / wpm * 60
    n = sum(1 for l in lines if l.get("act"))
    if n > max(1, int(secs / 30) * MAX_TAGS_PER_30S):
        bad.append(f"{n} act tags in about {secs:.0f} s of speech: at most one per 30 s")
    return bad


# who speaks -> Kokoro voice used for the reference clip and the fallback (None = the channel voice, am_michael). The prof is the
# default speaker, so his lines keep their old cache keys and old videos re-voice identically.
SPEAKERS = {"prof": None, "marie": "bf_emma"}


def who_of(line: dict) -> str:
    return line.get("who") or "prof"


def voice_key(line: dict) -> str:
    """Key of a voiced line in synth_lines() results: the text for the prof (as before), "<who>|text" for anyone else."""
    w = who_of(line)
    return line["say"] if w == "prof" else f"{w}|{line['say']}"


def key_for(line: dict) -> str:
    parts = [VERSION, line["say"], line.get("emotion"), line.get("act")]
    if who_of(line) != "prof":
        parts.append(who_of(line))
    return hashlib.sha1(json.dumps(parts).encode()).hexdigest()[:12]


def reference(who: str = "prof") -> Path:
    if who not in SPEAKERS:
        raise KeyError(f"no voice for speaker {who!r}")
    ref = REF if who == "prof" else REF.with_name(f"ref_{SPEAKERS[who]}.wav")
    if not ref.exists():
        from commentary import voice
        ref.parent.mkdir(parents=True, exist_ok=True)
        voice.synth(REF_TEXT, ref, 1.0, SPEAKERS[who])
    return ref


def run_batch(jobs: list[dict], out_dir: Path, log=print) -> dict:
    """One runner process for a list of {id, text, exaggeration, cfg_weight, seed, turbo}. -> {"done": [...], "failed": {...}}."""
    out_dir.mkdir(parents=True, exist_ok=True)
    jf = out_dir / "job.json"
    jf.write_text(json.dumps({"ref_wav": str(reference()), "out_dir": str(out_dir), "lines": jobs}), encoding="utf-8")
    r = subprocess.run([str(VENV_PY), str(RUNNER), str(jf)], capture_output=True, text=True, timeout=60 * 60,
                       cwd=str(VENV_PY.parents[2]))
    for ln in reversed(r.stdout.strip().splitlines()):
        try:
            return json.loads(ln)
        except Exception:
            continue
    log(f"  chatterbox runner gave no result: {r.stderr[-300:]}")
    return {"done": [], "failed": {j["id"]: "runner failed" for j in jobs}}


_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                                     "sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "_"}


def spoken_numbers(words: list[str]) -> list[str]:
    """'seventy-five percent' and Whisper's '75%' compare equal: number words become digits, 'percent' is dropped (the % sign is
    already stripped by the normaliser), 'hundred' multiplies."""
    out, n = [], None
    for w in [x for t in words for x in t.split("-")]:
        if w in _UNITS or w in _TENS:
            n = (n or 0) + _UNITS.get(w, _TENS.get(w, 0))
            continue
        if w == "hundred" and n is not None:
            n *= 100
            continue
        if n is not None:
            out.append(str(n)); n = None
        if w not in ("percent", "per", "cent"):
            out.append(w)
    if n is not None:
        out.append(str(n))
    return out


def _same_word(a: str, b: str) -> bool:
    """Equal, or a near-spelling Whisper's small model writes for the same sound (Bonn/Bond, roots/routes) in words of 4+ letters."""
    if a == b:
        return True
    if min(len(a), len(b)) < 4 or a.isdigit() or b.isdigit():
        return False
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.7


def heard_miss(text: str, heard: str) -> float:
    """Fraction of the line's words not heard in order (numbers and near-homophones forgiven)."""
    from qc import ears
    ref = spoken_numbers(ears._norm(re.sub(r"\[[a-z]+\]", "", text)))
    hyp = spoken_numbers(ears._norm(heard))
    if not ref:
        return 0.0
    prev = [0] * (len(hyp) + 1)
    for r in ref:
        cur = [0]
        for j, h in enumerate(hyp, 1):
            cur.append(prev[j - 1] + 1 if _same_word(r, h) else max(prev[j], cur[j - 1]))
        prev = cur
    return 1 - prev[-1] / len(ref)


def heard_ok(text: str, wav: Path) -> bool:
    """Whisper hears (almost) every word, and the take is not much longer than the words need (no babbling tail)."""
    import soundfile as sf
    from qc import ears
    words = ears.transcribe(wav, model="base")
    said = ears._norm(re.sub(r"\[[a-z]+\]", "", text))
    if heard_miss(text, " ".join(w for _, _, w in words)) > max(0.2, 1.01 / max(1, len(said))):   # one odd word is ok
        return False
    info = sf.info(str(wav))
    return info.duration <= 1.5 + len(said) * 0.75


def synth_lines(lines: list[dict], vdir: Path, log=print) -> dict:
    """Voice every distinct line. -> {say: {"wav": path, "engine": "chatterbox" | "chatterbox-turbo" | "kokoro"}} (cached in vdir)."""
    vdir.mkdir(parents=True, exist_ok=True)
    out, todo = {}, {}
    for l in lines:
        k = key_for(l)
        f = vdir / f"x_{k}.wav"
        meta = vdir / f"x_{k}.json"
        if f.exists() and meta.exists():
            out[voice_key(l)] = {"wav": str(f), "engine": json.loads(meta.read_text(encoding="utf-8"))["engine"]}
        else:
            todo[k] = l
    if todo and available():
        tmp = vdir / "chatterbox_tmp"
        for attempt in range(TRIES):
            if not todo:
                break
            log(f"  expressive voice: {len(todo)} line(s), take {attempt + 1}")
            jobs = [{"id": k, "text": text_for(l), "exaggeration": params(l.get("emotion"))[0], "cfg_weight": params(l.get("emotion"))[1],
                     "seed": 1000 * attempt + int(k[:4], 16) % 997, "turbo": bool(l.get("act")),
                     **({"ref_wav": str(reference(who_of(l)))} if who_of(l) != "prof" else {})} for k, l in todo.items()]
            res = run_batch(jobs, tmp, log)
            for k in list(todo):
                w = tmp / f"{k}.wav"
                if k in res.get("done", []) and w.exists() and heard_ok(todo[k]["say"], w):
                    f = vdir / f"x_{k}.wav"
                    trim_silence(w, f)
                    pace(f, todo[k]["say"])
                    eng = "chatterbox-turbo" if todo[k].get("act") else "chatterbox"
                    (vdir / f"x_{k}.json").write_text(json.dumps({"engine": eng, "take": attempt + 1}), encoding="utf-8")
                    out[voice_key(todo[k])] = {"wav": str(f), "engine": eng}
                    del todo[k]
    for k, l in todo.items():                                   # Kokoro for whatever Chatterbox could not say cleanly
        from commentary import voice
        f = vdir / f"x_{k}.wav"
        voice.synth(l["say"], f, 1.0, SPEAKERS.get(who_of(l)))
        (vdir / f"x_{k}.json").write_text(json.dumps({"engine": "kokoro"}), encoding="utf-8")
        out[voice_key(l)] = {"wav": str(f), "engine": "kokoro"}
    return out


def trim_silence(src: Path, dest: Path, floor: float = 0.012, keep: float = 0.06) -> None:
    """Cut leading/trailing near-silence (Chatterbox leaves some), keep `keep` s of air, mono float32 at the source rate."""
    import numpy as np
    import soundfile as sf
    x, sr = sf.read(str(src), dtype="float32")
    if x.ndim > 1:
        x = x.mean(axis=1)
    env = np.convolve(np.abs(x), np.ones(int(0.02 * sr)) / int(0.02 * sr), mode="same")
    on = np.where(env > floor)[0]
    if len(on):
        a, b = max(0, on[0] - int(keep * sr)), min(len(x), on[-1] + int(keep * sr))
        x = x[a:b]
    sf.write(str(dest), x, sr)


def pace(path: Path, text: str, max_wpm: float = MAX_WPM) -> float:
    """Slow a take that runs faster than max_wpm (ffmpeg atempo keeps the pitch). Returns the tempo used (1.0 = untouched)."""
    import soundfile as sf
    words = len(re.sub(r"\[[a-z]+\]", "", text).split())
    dur = sf.info(str(path)).duration
    wpm = words / max(dur, 0.1) * 60
    if wpm <= max_wpm or words < 4:
        return 1.0
    tempo = max(MIN_TEMPO, max_wpm / wpm)
    tmp = path.with_name(path.stem + "_t.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-filter:a", f"atempo={tempo:.4f}", str(tmp)], check=True)
    tmp.replace(path)
    return tempo
