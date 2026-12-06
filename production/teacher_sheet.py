"""Teacher v2 sheets made with Gemini's image model ("Nano Banana"), from the channel's own teacher_sheet.webp as the reference.
1. `pose_sheet()`  -> assets/identity/teacher_poses_v2.png : 12 half-body poses, mouth closed, pointing poses hold an EMPTY fist
   (the stick is drawn by code so it can aim at the exact item being spoken about).
2. `viseme_edits()` -> assets/identity/visemes_v2/<pose>_<viseme>.png : every pose tile re-drawn with only the mouth changed.
If Gemini cannot make them, the human can run PROMPT_POSES / VISEME_PROMPT in Nano Banana and drop the files in the same places."""
import io
import time
from pathlib import Path

from PIL import Image

from config import settings as S

ID = S.ROOT / "assets" / "identity"
REF = ID / "teacher_sheet.webp"
POSES_OUT = ID / "teacher_poses_v2.png"
VIS_DIR = ID / "visemes_v2"
IMAGE_MODELS = ("gemini-3-pro-image", "gemini-3.1-flash-image")
TRANSIENT = ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "DEADLINE", "500", "INTERNAL")

# row-major, 4 x 3
POSES2 = ["idle", "point", "point_up", "point_down",
          "shrug", "explain", "shock", "wave",
          "think", "laugh", "count", "lean"]

PROMPT_POSES = (
    "Make a NEW character sheet of the EXACT same cartoon teacher as in the reference image: same face, wild white hair, round glasses, "
    "white moustache, white shirt, navy dotted bow tie, brown tweed jacket, same thick outline and colouring style. "
    "Layout: 4 columns x 3 rows, 12 cells, each cell the same size, the teacher shown from the waist up exactly like the reference "
    "(same scale and the same height in every cell, head at the same height), centred in the cell, on a flat plain dark green "
    "background exactly like the reference, no chalk marks, no text, no numbers, no sweat drops, no props, nothing held in the hands. "
    "His mouth is CLOSED and relaxed in EVERY cell. Face the viewer, body turned slightly to the viewer's right. "
    "Row 1: (1) standing relaxed, arms down; (2) right arm stretched straight out to the viewer's RIGHT at shoulder height, hand a closed "
    "fist holding nothing, the fist fully inside the cell; (3) same but the arm points up-right at 45 degrees, closed empty fist; "
    "(4) same but the arm points down-right at 30 degrees, closed empty fist. "
    "Row 2: (5) shrug, both palms up, eyebrows raised; (6) explaining, one open palm at chest height; (7) shocked, both hands up beside "
    "the face, eyebrows high, eyes wide; (8) waving hello with the right hand. "
    "Row 3: (9) thinking, hand on chin, eyes looking up; (10) laughing, eyes squeezed shut, shoulders up (mouth closed smile); "
    "(11) holding up one index finger to make a point; (12) leaning forward slightly, hands together, curious look. "
    "Arms and hands must stay fully inside their own cell; leave a clear gap between cells.")

VISEMES = {  # key -> how the mouth looks (the rest of the drawing must not change)
    "mbp": "lips pressed firmly together, as when saying M, B or P",
    "a": "jaw dropped wide open as when saying 'ah', dark mouth inside and tongue visible",
    "e": "mouth open in a wide stretched shape as when saying 'eh', top teeth showing",
    "ee": "lips stretched wide in a narrow grin, teeth together and showing, as when saying 'ee'",
    "o": "lips rounded into an open O as when saying 'oh'",
    "u": "lips pushed forward into a small tight round pucker as when saying 'oo'",
    "fv": "top front teeth resting on the lower lip as when saying F or V",
    "l": "mouth slightly open with the tongue tip touching the top teeth as when saying L or TH",
}
VISEME_PROMPT = ("Redraw this exact image with ONLY the mouth changed: {how}. Keep everything else pixel-identical: same pose, same face, "
                 "same glasses, moustache, hair, eyes, eyebrows, clothes, outline, colours, background, framing and size. Do not add text.")


def _client():
    from google import genai
    return genai.Client(api_key=S.key("gemini"))


def gen_image(prompt: str, refs: list[Image.Image], out: Path, aspect: str | None = None, size: str | None = "2K",
              models=IMAGE_MODELS, log=print) -> Path | None:
    """One Nano Banana call: refs + prompt -> PNG at out. Tries each model with retries; None if none returns an image."""
    from google.genai import types
    client = _client()
    for m in models:
        for attempt in range(4):
            try:
                cfg = {"response_modalities": ["IMAGE"]}
                ic = {}
                if aspect:
                    ic["aspect_ratio"] = aspect
                if size and "pro" in m:
                    ic["image_size"] = size
                if ic:
                    cfg["image_config"] = types.ImageConfig(**ic)
                r = client.models.generate_content(model=m, contents=[*refs, prompt], config=types.GenerateContentConfig(**cfg))
                for c in r.candidates or []:
                    for p in (c.content.parts if c.content else []) or []:
                        if getattr(p, "inline_data", None) and p.inline_data.data:
                            out.parent.mkdir(parents=True, exist_ok=True)
                            Image.open(io.BytesIO(p.inline_data.data)).convert("RGB").save(out)
                            log(f"  image from {m}: {out.name}")
                            return out
                log(f"  {m}: no image in the answer")
                break
            except Exception as e:
                log(f"  {m} attempt {attempt + 1}: {str(e)[:120]}")
                if not any(c in str(e) for c in TRANSIENT):
                    break
                time.sleep(8 * (attempt + 1))
    return None


def pose_sheet(log=print, force=False) -> Path | None:
    if POSES_OUT.exists() and not force:
        return POSES_OUT
    return gen_image(PROMPT_POSES, [Image.open(REF).convert("RGB")], POSES_OUT, aspect="4:3", log=log)


def viseme_edit(tile: Image.Image, vis: str, out: Path, log=print) -> Path | None:
    if out.exists():
        return out
    return gen_image(VISEME_PROMPT.format(how=VISEMES[vis]), [tile], out, aspect=None, size=None, log=log)
