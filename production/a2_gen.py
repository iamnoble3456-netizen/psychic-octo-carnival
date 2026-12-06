"""Niche A2: chalkboard illustrations made locally by Z-Image Turbo (Apache 2.0) through the ComfyUI already running on this PC.
No new Python packages: the project only talks to ComfyUI's HTTP API. If ComfyUI is not running, A2 falls back to Pexels photos.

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


def prompt_for(subject: str, style: str = "chalk") -> str:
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
