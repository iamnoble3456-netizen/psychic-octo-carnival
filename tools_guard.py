"""Health check (doctor), integrity seal and backups. Read-only except `seal` (writes config/protected.sha256) and `backup`
(writes a zip under work/_backups). Used by `cli.py doctor | seal | backup`. Never prints secret values."""
import hashlib
import json
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from config import settings as S

ROOT = S.ROOT
SEAL = ROOT / "config" / "protected.sha256"
# Code and config whose silent change could break videos or posting. Skills/rules/docs are NOT sealed (they are meant to evolve).
PROTECTED = ["cli.py", "config/settings.py", "config/schedule.json", "config/channel.json", "config/sfx.json", "config/bumpers.json", "config/bumper_pool.json", "config/formats.json",
             "production/*.py", "qc/*.py", "publish/*.py", "commentary/*.py", "audio/*.py", "db/*.py", "ingestion/*.py",
             "review/*.py", "prep/*.py", "tests/*.py"]
BACKUP_GLOBS = PROTECTED + ["skills/*.md", "rules/*.md", "AGENTS.md", "CLAUDE.md", "CHANGELOG.md", "work/stopscroll.db",
                            "work/audio/index.json", "work/audio/bgm_scored.json", "config/protected.sha256"]


def _files(globs) -> list[Path]:
    out = []
    for g in globs:
        out += [p for p in sorted(ROOT.glob(g)) if p.is_file() and "__pycache__" not in p.parts]
    return out


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def seal() -> int:
    m = {p.relative_to(ROOT).as_posix(): _sha(p) for p in _files(PROTECTED)}
    SEAL.write_text(json.dumps(m, indent=1, sort_keys=True), encoding="utf-8")
    return len(m)


def drift() -> tuple[list[str], list[str], list[str]]:
    """(changed, missing, new) versus the last seal."""
    if not SEAL.exists():
        return [], [], []
    old = json.loads(SEAL.read_text(encoding="utf-8"))
    cur = {p.relative_to(ROOT).as_posix(): _sha(p) for p in _files(PROTECTED)}
    return ([k for k in old if k in cur and old[k] != cur[k]], [k for k in old if k not in cur], [k for k in cur if k not in old])


def backup(keep: int = 10) -> Path:
    d = ROOT / "work" / "_backups"
    d.mkdir(parents=True, exist_ok=True)
    z = d / f"backup_{time.strftime('%Y%m%d_%H%M%S')}.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in _files(BACKUP_GLOBS):
            zf.write(p, p.relative_to(ROOT).as_posix())
        for p in (ROOT / "work" / "tasks" / "done").rglob("result.json"):   # every joke / analysis ever written
            zf.write(p, p.relative_to(ROOT).as_posix())
    old = sorted(d.glob("backup_*.zip"))
    for p in old[:-keep]:
        p.unlink()
    return z


# ---------------- doctor ----------------
def _cmd(args, timeout=20) -> tuple[int, str]:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout + r.stderr)
    except Exception as e:
        return 127, str(e)


def doctor(run_tests: bool = False) -> int:
    """Prints PASS/WARN/FAIL lines with the fix for each. Returns the number of FAILs."""
    res = []

    def add(level, what, fix=""):
        res.append((level, what, fix))

    py = sys.version_info
    add("PASS" if (ROOT / ".venv").exists() else "FAIL", "main virtualenv .venv", "python -m venv .venv ; .venv\\Scripts\\pip install -r requirements.txt")
    add("PASS" if (ROOT / ".venv-omni").exists() else "WARN", "omni watcher env .venv-omni (optional: cli.py listen)", "see skills/watch-review.md")
    for t in ("ffmpeg", "ffprobe"):
        rc, _ = _cmd([t, "-version"])
        add("PASS" if rc == 0 else "FAIL", f"{t} on PATH", "install FFmpeg and add it to PATH")
    rc, out = _cmd(["ffmpeg", "-hide_banner", "-encoders"])
    add("PASS" if "h264_nvenc" in out else "WARN", "NVIDIA encoder h264_nvenc (GPU render)", "update the NVIDIA driver, or change the codec in production/render.py to libx264")
    for k in S.KEYS:
        have = bool(S.key(k))
        need = k in ("pexels", "pixabay", "freesound", "jamendo")
        add("PASS" if have else ("FAIL" if need else "WARN"), f"key {S.KEYS[k]} set" + ("" if need else " (optional)"),
            f"set it at Windows User scope: [Environment]::SetEnvironmentVariable('{S.KEYS[k]}','<value>','User') (never in files)")
    kd = S.WORK / "voices" / "kokoro"
    ok = (kd / "kokoro-v1.0.onnx").exists() and (kd / "voices-v1.0.bin").exists()
    add("PASS" if ok else "FAIL", "Kokoro voice model files", "download kokoro-v1.0.onnx and voices-v1.0.bin into work/voices/kokoro/")
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as r:
            names = [m["name"] for m in json.loads(r.read())["models"]]
        add("PASS" if any(S.WATCHER_MODEL in n for n in names) else "WARN", f"Ollama running with {S.WATCHER_MODEL} (frame watcher)",
            f"ollama pull {S.WATCHER_MODEL}")
    except Exception:
        add("WARN", "Ollama not reachable (frame watcher: cli.py watch)", "start the Ollama app")
    try:
        from db import store
        n = store.conn().execute("SELECT COUNT(*) n FROM clips").fetchone()["n"]
        add("PASS" if n else "WARN", f"database opens ({n} clips)", "")
    except Exception as e:
        add("FAIL", f"database: {e}", "restore work/stopscroll.db from work/_backups (see skills/run-pipeline.md)")
    for f in ("config/channel.json", "config/schedule.json", "config/sfx.json", "config/bumpers.json", "config/bumper_pool.json", "config/formats.json"):
        try:
            json.loads((ROOT / f).read_text(encoding="utf-8"))
            add("PASS", f"{f} is valid JSON")
        except Exception as e:
            add("FAIL", f"{f}: {e}", "restore it from work/_backups")
    sc = S.WORK / "audio" / "bgm_scored.json"
    good = [v for v in json.loads(sc.read_text(encoding="utf-8")).values() if v.get("ok") and v.get("score", 0) >= 0.4] if sc.exists() else []
    add("PASS" if len(good) >= 8 else "WARN", f"{len(good)} scored music tracks (need >= 8 for variety)", "cli.py audio 'upbeat playful instrumental' --source jamendo -n 10")
    try:
        sf = json.loads((ROOT / "config" / "sfx.json").read_text(encoding="utf-8"))
        miss = [k for k, v in sf.items() if not (ROOT / v["file"]).exists()]
        add("PASS" if not miss else "FAIL", "all sound-effect files exist" + (f" (missing: {miss})" if miss else ""), "cli.py audio 'boing' --kind sfx")
    except Exception:
        pass
    add("PASS" if (ROOT / "config" / "secrets" / "client_secret.json").exists() else "WARN", "YouTube OAuth client_secret.json", "see skills/publish.md")
    add("PASS" if (ROOT / "config" / "secrets" / "token.json").exists() else "WARN", "YouTube login done (token.json)", ".venv\\Scripts\\python cli.py auth")
    try:
        from publish import queue
        d, info = queue.supply_days()
        add("PASS" if d >= 7 else "WARN", f"content runway ~{d:.0f} days at level {queue.cfg()['level']} ({info})",
            "ingest + prep + write jokes for ~15 more clips (skills/run-pipeline.md section A-B)")
    except Exception:
        pass
    try:
        from production import bumpers
        small = {n: len(bumpers.pool(n)) for n in bumpers.KINDS if len(bumpers.pool(n)) < 5}
        add("PASS" if not small else "WARN", "bumper pool has >= 5 variants per kind" + (f" (short: {small})" if small else ""),
            "add variants to config/bumper_pool.json so intros/outros do not repeat")
    except Exception as e:
        add("FAIL", f"bumper pool: {e}", "restore config/bumper_pool.json from work/_backups")
    ch, ms, new = drift()
    if not SEAL.exists():
        add("WARN", "no integrity seal yet", ".venv\\Scripts\\python cli.py seal")
    elif ch or ms:
        add("WARN", f"code/config changed since last seal: {', '.join((ch + ms)[:6])}{' ...' if len(ch + ms) > 6 else ''}",
            "if YOU changed them on purpose: run tests, then cli.py seal. If not: restore from work/_backups")
    else:
        add("PASS", "protected files match the seal" + (f" ({len(new)} new files not sealed)" if new else ""))
    if run_tests:
        rc, out = _cmd([sys.executable, "-m", "pytest", "tests", "-q"], timeout=300)
        add("PASS" if rc == 0 else "FAIL", "unit tests: " + out.strip().splitlines()[-1] if out.strip() else "unit tests", "read the failure; do not delete tests")
    for lvl, what, fix in res:
        print(f"[{lvl}] {what}" + (f"\n        fix: {fix}" if lvl != "PASS" and fix else ""))
    fails = sum(1 for r in res if r[0] == "FAIL")
    print(f"\n{sum(r[0] == 'PASS' for r in res)} pass, {sum(r[0] == 'WARN' for r in res)} warn, {fails} FAIL")
    return fails
