"""Niche A2: chalkboard illustrations made locally by Z-Image Turbo (Apache 2.0) through the ComfyUI already running on this PC.
No new Python packages: the project only talks to ComfyUI's HTTP API. If ComfyUI is not running it is STARTED (ensure_running);
if it cannot start, the build stops (ComfyUnavailable) unless --allow-photos was given (2026-12-08).

Copyright rule: the prompt draws the TRAIT with faceless figures, never the named character (that stays a name on the chip)."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

API = os.environ.get("A2_COMFY_URL", "http://127.0.0.1:8188")
MODEL = "z_image_turbo_bf16.safetensors"          # Apache 2.0 (Tongyi-MAI): commercial use allowed
ENCODER = "qwen_3_4b.safetensors"
VAE = "ae.safetensors"
W, H = 1216, 768                                  # wide: the card shows it above the name chip
STEPS = 9
TIMEOUT = 300
LICENSE = "Illustration generated locally with Z-Image Turbo (Apache 2.0)"

LEAD = ("2D chalkboard illustration, everything is drawn by hand with white and yellow chalk, flat sketchy chalk strokes, "
        "not a photo, not 3D. The drawing shows:")
STYLE = ("White chalk drawing on a dark green-black school blackboard, loose hand-drawn chalk lines with smudges and dust, "
         "anonymous faceless simple human figures, a soft yellow spotlight from above, symbolic and easy to read at a glance, "
         "centred composition with empty blackboard around the subject, no text, no letters, no words, no numbers, no logo")


# everyday "you've seen this" scenes for the long-form (warm colour cartoon, same faceless rule as the chalk cards)
LIFE_LEAD = "Warm flat 2D cartoon illustration of an everyday modern scene, not a photo, not 3D. The picture shows:"
LIFE_STYLE = ("simple rounded cartoon people with plain blank faces (no eyes, no mouth), soft warm colours, clean thick outlines, "
              "a clear easy-to-read moment, centred, plain simple background, no text, no letters, no words, no numbers, no logo, no brand")


# the famous character itself (2026-12-18, the human: the card shows a recognisable character like the reference Short): a clean colour cartoon
CHAR_LEAD = "Flat 2D colour cartoon illustration, clean thick outlines, not a photo, not 3D. A head-and-shoulders portrait of"
CHAR_STYLE = ("instantly recognisable, facing the viewer, plain dark green background, centred, no text, no letters, no words, no numbers, "
              "no logo, no frame")
CHAR_SIZE = (1152, 976)                         # the card slot's shape (812 x 692) at about 1.4x


def prompt_for(subject: str, style: str = "chalk") -> str:
    if style == "character":
        return f"{CHAR_LEAD} {subject.strip().rstrip('.')}. {CHAR_STYLE}"
    if style == "life":
        return f"{LIFE_LEAD} {subject.strip().rstrip('.')}. {LIFE_STYLE}"
    return f"{LEAD} {subject.strip().rstrip('.')}. {STYLE}"


def _get(path: str, timeout: float = 5):
    return json.load(urllib.request.urlopen(API + path, timeout=timeout))


def _post(path: str, data: dict, timeout: float = 10):
    req = urllib.request.Request(API + path, json.dumps(data).encode(), {"Content-Type": "application/json"})
    body = urllib.request.urlopen(req, timeout=timeout).read()
    return json.loads(body) if body.strip() else {}


def available() -> tuple[bool, str]:
    """(True, '') when ComfyUI is up and has the model, its text encoder and its VAE."""
    try:
        have = {"diffusion_models": MODEL, "text_encoders": ENCODER, "vae": VAE}
        for folder, name in have.items():
            if name not in _get(f"/models/{folder}"):
                return False, f"ComfyUI has no {folder}/{name}"
        return True, ""
    except Exception as e:
        return False, f"ComfyUI not reachable at {API} ({str(e)[:60]})"


# ---------------------------------------------------------------- ComfyUI on demand (the human, 2026-12-08: "In A2, photos showed up
# instead of drawn cards because ComfyUI wasn't running ... never silently downgrade drawn cards to raw photos")
ALLOW_PHOTOS = False            # set by `cli.py niche a2 --allow-photos`: only then may a missing ComfyUI fall back to photos
START_WAIT = 240                # s to wait for a ComfyUI we launched to load and list the models
LOG = Path(__file__).resolve().parents[1] / "logs" / "comfyui.log"


class ComfyUnavailable(RuntimeError):
    """ComfyUI could not be reached or started: drawn cards cannot be made."""


def find_install() -> dict | None:
    """How to start ComfyUI on this PC: A2_COMFY_CMD (a full command line, run in A2_COMFY_CWD) wins; else the ComfyUI Desktop
    install under ~/ComfyUI-Installs/* (its own venv python, ComfyUI/main.py, and the Desktop app's extra-model-paths file so the
    models it already knows are found); else ~/ComfyUI or C:/ComfyUI with a venv."""
    cmd = os.environ.get("A2_COMFY_CMD")
    if cmd:
        return {"cmd": cmd, "cwd": os.environ.get("A2_COMFY_CWD") or None, "shell": True}
    home = Path.home()
    port = urllib.parse.urlparse(API).port or 8188
    for base in sorted((home / "ComfyUI-Installs").glob("*"), key=lambda q: q.stat().st_mtime, reverse=True) \
            if (home / "ComfyUI-Installs").exists() else []:
        py = base / "ComfyUI" / ".venv" / "Scripts" / "python.exe"
        if not py.exists() or not (base / "ComfyUI" / "main.py").exists():
            continue
        args = [str(py), "-s", "ComfyUI\\main.py", "--listen", "127.0.0.1", "--port", str(port), "--disable-auto-launch"]
        cfgs = sorted((Path(os.environ.get("APPDATA", "")) / "Comfy Desktop" / "instance-model-paths").glob("*.yaml"),
                      key=lambda q: q.stat().st_mtime, reverse=True)
        if cfgs:
            args += ["--extra-model-paths-config", str(cfgs[0])]
        shared = home / "ComfyUI-Shared"
        if shared.exists():
            args += ["--input-directory", str(shared / "input"), "--output-directory", str(shared / "output")]
        return {"cmd": args, "cwd": str(base), "shell": False}
    for base in (home / "ComfyUI", Path("C:/ComfyUI")):
        for py in (base / ".venv" / "Scripts" / "python.exe", base / "venv" / "Scripts" / "python.exe"):
            if py.exists() and (base / "main.py").exists():
                return {"cmd": [str(py), "main.py", "--listen", "127.0.0.1", "--port", str(port), "--disable-auto-launch"],
                        "cwd": str(base), "shell": False}
    return None


def _up() -> bool:
    try:
        _get("/system_stats", timeout=3)
        return True
    except Exception:
        return False


def ensure_running(log=print, wait: float = START_WAIT) -> tuple[bool, str]:
    """ComfyUI ready with the Z-Image files: (True, how). Not running -> start it in the background (logs/comfyui.log) and wait for
    it. (False, why) only when it cannot be started or the model files are missing."""
    ok, why = available()
    if ok:
        return True, "already running"
    if not _up():
        inst = find_install()
        if not inst:
            return False, f"{why}; no ComfyUI install found to start (set A2_COMFY_CMD and A2_COMFY_CWD)"
        import subprocess
        LOG.parent.mkdir(parents=True, exist_ok=True)
        log(f"  ComfyUI is not running: starting it ({inst['cwd'] or 'A2_COMFY_CMD'}), log -> {LOG.name}")
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0) \
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        fh = open(LOG, "ab")
        subprocess.Popen(inst["cmd"], cwd=inst["cwd"], shell=inst["shell"], stdout=fh, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, creationflags=flags, close_fds=True)
        t0 = time.time()
        while time.time() - t0 < wait:
            time.sleep(3)
            if _up():
                break
        else:
            return False, f"started ComfyUI but it did not answer within {wait:.0f} s (see logs/{LOG.name})"
        log(f"  ComfyUI is up after {time.time() - t0:.0f} s")
    t0 = time.time()
    while time.time() - t0 < 60:                                   # the model lists can lag a few seconds behind the server
        ok, why = available()
        if ok:
            return True, "started"
        time.sleep(3)
    return False, why


def require(log=print, what: str = "drawn cards") -> bool:
    """Start ComfyUI if needed. Returns True when it is ready. When it is not: raise ComfyUnavailable, unless ALLOW_PHOTOS (then log
    loudly and return False so the caller may use photos)."""
    ok, why = ensure_running(log)
    if ok:
        return True
    msg = f"ComfyUI unavailable for {what}: {why}"
    if ALLOW_PHOTOS:
        log(f"  WARNING {msg} -> photos ALLOWED by --allow-photos")
        return False
    raise ComfyUnavailable(msg + ". Start ComfyUI (or fix the line above) and run again, or pass --allow-photos to accept photos.")


def workflow(prompt: str, seed: int, size: tuple[int, int] = (W, H)) -> dict:
    """The Z-Image Turbo graph (ComfyUI API format)."""
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": MODEL, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": ENCODER, "type": "lumina2"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": VAE}},
        "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 3.0}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": prompt}},
        "6": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["5", 0]}},
        "7": {"class_type": "EmptySD3LatentImage", "inputs": {"width": size[0], "height": size[1], "batch_size": 1}},
        "8": {"class_type": "KSampler", "inputs": {"model": ["4", 0], "positive": ["5", 0], "negative": ["6", 0], "latent_image": ["7", 0],
              "seed": seed, "steps": STEPS, "cfg": 1.0, "sampler_name": "res_multistep", "scheduler": "simple", "denoise": 1.0}},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
        "10": {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": "niche_a2"}},
    }


def seed_for(prompt: str, attempt: int) -> int:
    """Same prompt + attempt -> same picture (re-runs reuse the cache, attempt 2 is a genuinely different drawing)."""
    return int(hashlib.sha1(f"{prompt}|{attempt}".encode()).hexdigest()[:8], 16)


def generate(subject: str, dest: Path, attempt: int = 0, size: tuple[int, int] = (W, H), style: str = "chalk") -> Path:
    """Draw `subject` into dest (PNG) at `size` (multiples of 16). Cached: an existing dest is returned as is. Raises on any ComfyUI error."""
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 10_000:
        return dest
    prompt = prompt_for(subject, style)
    pid = _post("/prompt", {"prompt": workflow(prompt, seed_for(prompt, attempt), size)})["prompt_id"]
    t0 = time.time()
    while time.time() - t0 < TIMEOUT:
        time.sleep(1.0)
        h = _get(f"/history/{pid}")
        if pid not in h:
            continue
        st = h[pid].get("status", {})
        if st.get("status_str") == "error":
            raise RuntimeError(f"ComfyUI error: {json.dumps(st.get('messages'))[:300]}")
        for node in h[pid].get("outputs", {}).values():
            for im in node.get("images", []):
                q = urllib.parse.urlencode({"filename": im["filename"], "subfolder": im["subfolder"], "type": im["type"]})
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(urllib.request.urlopen(f"{API}/view?{q}", timeout=30).read())
                return dest
        raise RuntimeError("ComfyUI finished without an image")
    raise TimeoutError(f"no image after {TIMEOUT} s")


def free() -> None:
    """Unload the model from the GPU so the vision model, the voice and the render get the VRAM back."""
    try:
        _post("/free", {"unload_models": True, "free_memory": True})
    except Exception:
        pass


def screen_art(path: Path, term: str, subject: str) -> dict:
    """Local vision model, A2's art prompt: does the drawing show the idea, with no readable words, logo, real or famous likeness or a
    trademarked object? (Symbolic poses are the point of a drawing, so the photo rule against staged gestures does not apply.)
    ok=False rejects it; when the model is unavailable the drawing is accepted but flagged."""
    from PIL import Image
    from review import watcher
    try:
        im = Image.open(path).convert("RGB")
        im.thumbnail((768, 768))
        buf = io.BytesIO(); im.save(buf, "JPEG", quality=88)
        ans = watcher.ask([base64.b64encode(buf.getvalue()).decode()],
                          f"This chalk drawing will illustrate the word '{term}' on an educational video. Wanted: {subject}. Reply ONLY JSON: "
                          '{"fits": true/false, "words": true/false, "logo_or_brand": true/false, "real_or_famous_likeness": true/false, '
                          '"trademark_object": true/false, "view": "clear"|"cluttered"|"dark"}. '
                          "fits = the drawing roughly shows what is wanted. words = readable words or letters (digits on a clock face do "
                          "not count). logo_or_brand = any brand logo. real_or_famous_likeness = it looks like a specific real person or a "
                          "famous film, cartoon or game character. trademark_object = a famous trademarked object such as an award "
                          "statuette, a mascot or a branded product. view = clear if easy to read at a small size.", keep="20m")
    except Exception as e:
        return {"checked": False, "ok": True, "why": f"vision check unavailable: {str(e)[:60]}", "view": None}
    view = str(ans.get("view", "")).strip().lower() or None
    base = {"checked": True, "view": view}
    if ans.get("fits") is not True:
        return {**base, "ok": False, "why": "does not show the idea"}
    for k, why in (("words", "readable words"), ("logo_or_brand", "a logo"), ("real_or_famous_likeness", "looks like a real or famous character"),
                   ("trademark_object", "a trademarked object")):
        if ans.get(k) is True:
            return {**base, "ok": False, "why": why}
    return {**base, "ok": True, "why": "model approved the drawing"}


def screen_character(path: Path, who: str) -> dict:
    """Local vision model: is this a clean cartoon of `who` with no readable words or logo? (A famous likeness is the point here, so that
    rule of screen_art does not apply.) When the model is unavailable the drawing is accepted but flagged."""
    from PIL import Image
    from review import watcher
    seen = Path(path).with_suffix(".verdict.json")                     # one verdict per picture: the model is not deterministic, and a
    key = hashlib.sha1(Path(path).read_bytes()).hexdigest() + "|" + who  # card that passed once must not flip to a photo on the next build
    if seen.exists():
        old = json.loads(seen.read_text(encoding="utf-8"))
        if old.get("key") == key and old.get("ok"):
            return {k: old[k] for k in ("checked", "ok", "why")}
    v = _screen_character(path, who, Image, watcher)
    if v["checked"] and v["ok"]:
        seen.write_text(json.dumps({"key": key, **v}), encoding="utf-8")
    return v


def _screen_character(path: Path, who: str, Image, watcher) -> dict:
    try:
        im = Image.open(path).convert("RGB")
        im.thumbnail((768, 768))
        buf = io.BytesIO(); im.save(buf, "JPEG", quality=88)
        ans = watcher.ask([base64.b64encode(buf.getvalue()).decode()],
                          f"This cartoon portrait should show {who}. Reply ONLY JSON: "
                          '{"fits": true/false, "words": true/false, "logo_or_brand": true/false, "view": "clear"|"cluttered"|"dark"}. '
                          "fits = it plausibly shows that character (one character, face visible). words = readable words or letters. "
                          "logo_or_brand = any brand logo. view = clear if easy to read at a small size.", keep="20m")
    except Exception as e:
        return {"checked": False, "ok": True, "why": f"vision check unavailable: {str(e)[:60]}"}
    if ans.get("fits") is not True:
        return {"checked": True, "ok": False, "why": "does not look like the character"}
    for k, why in (("words", "readable words"), ("logo_or_brand", "a logo")):
        if ans.get(k) is True:
            return {"checked": True, "ok": False, "why": why}
    return {"checked": True, "ok": True, "why": "model approved the drawing"}
