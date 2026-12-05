"""Local AI upscaling of RGBA sprites with a Real-ESRGAN anime x4 ONNX model (assets/models/, run only through onnxruntime).
Returns None when the model file is absent so callers can fall back to a plain resize."""
import hashlib
from functools import lru_cache

import numpy as np
from PIL import Image, ImageFilter

from config import settings as S

MODEL = S.ROOT / "assets" / "models" / "RealESR-AnimeVideo-x4v3.onnx"
SHA256 = "3d2dc0af5e2cdf3a31655c4c673df9ad74f14775d74237bd0dc68fc885bd6841"
SIZE = 2495473


def model_ok() -> bool:
    """The file is the one the user approved (size and SHA-256 match). Anything else is never loaded."""
    if not MODEL.exists() or MODEL.stat().st_size != SIZE:
        return False
    h = hashlib.sha256(MODEL.read_bytes()).hexdigest()
    return h == SHA256


@lru_cache(maxsize=1)
def _session():
    import onnxruntime as ort
    return ort.InferenceSession(str(MODEL), providers=["CPUExecutionProvider"])


def _bleed(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Fill transparent pixels with the colours of nearby opaque ones so the network does not see a hard dark/green edge."""
    a = alpha[..., None] / 255.0
    out = rgb.astype("float32")
    filled = out * a
    wsum = a.copy()
    for rad in (3, 8, 20):
        blur = np.stack([np.asarray(Image.fromarray(np.clip(filled[..., i] * 255 / max(1, 255), 0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(rad))) for i in range(3)], -1).astype("float32")
        wb = np.asarray(Image.fromarray((wsum[..., 0] * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(rad))).astype("float32")[..., None] / 255
        est = blur / np.maximum(wb, 1e-3)
        out = np.where(a < 0.5, np.where(wb > 0.02, est, out), out)
    return np.clip(out, 0, 255)


def upscale_rgba(t: np.ndarray, scale: int = 3):
    """t: HxWx4 uint8 -> (H*scale)x(W*scale)x4 uint8 using the x4 network then a Lanczos resize to `scale`; None if the model is unavailable."""
    if not model_ok():
        return None
    H, W = t.shape[:2]
    rgb = _bleed(t[..., :3], t[..., 3])
    x = (rgb / 255.0).astype("float32").transpose(2, 0, 1)[None]
    y = _session().run(None, {"input": x})[0][0].transpose(1, 2, 0)
    y = (np.clip(y, 0, 1) * 255).astype("uint8")
    size = (W * scale, H * scale)
    rgb_up = np.asarray(Image.fromarray(y).resize(size, Image.LANCZOS))
    alpha = np.asarray(Image.fromarray(t[..., 3]).resize(size, Image.LANCZOS)).astype("float32") / 255
    alpha = np.clip((alpha - 0.2) / 0.5, 0, 1)                           # trim only the faintest fringe; thin hair wisps stay
    alpha = np.asarray(Image.fromarray((alpha * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(0.5)))
    core = np.asarray(Image.fromarray((alpha > 235).astype("uint8") * 255).filter(ImageFilter.MinFilter(3)))   # solid interior
    rgb_clean = _bleed(rgb_up, core)                                     # edge-band colours come from just inside, not from the key spill
    band = (alpha > 0)[..., None] & (core < 250)[..., None]
    rgb_up = np.where(band, rgb_clean, rgb_up).astype("uint8")
    return np.dstack([rgb_up, alpha])
