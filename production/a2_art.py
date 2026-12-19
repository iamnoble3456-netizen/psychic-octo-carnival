"""NICHE A2 card art: the picture that sits in each photo slot of the classroom board (diffshort.build_v2 draws it like a photo).
A card = a licensed everyday photo (Pexels) or, without one, a dark chalkboard panel; a colour icon badge (Segoe UI Emoji, the same Windows
font licence as the Arial Black captions); and the yellow chip "think: <character>" that names a familiar character in text only. Without
a picture of the character in assets/a2_stills/ the famous character is only named. 2026-12-16 (the human): when the human has put a
picture there (a film still, like the reference Short), the card is that picture alone; the human supplies and owns those files."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

CARD_W, CARD_H = 812, 692                       # 2x diffshort's photo slot (406 x 346): the slot cover-crops it without losing anything
SAFE = 0.06                                     # build_v2 pushes in up to 10 %: keep text this far from every edge
FONT = "C:/Windows/Fonts/ariblk.ttf"
EMOJI_FONT = "C:/Windows/Fonts/seguiemj.ttf"
NAME_FONT = "C:/Windows/Fonts/arialbd.ttf"      # narrower than Arial Black: a character's full name fits at a readable size
CHIP_SIZES = (76, 70, 64, 58, 52)               # the card is shown at half size: 52 here is ~26 px on the board (32 when the card is enlarged)
THINK_SIZE = 36
CHIP_PAD = 28
CHIP_MAX_W = int(CARD_W * (1 - 2 * SAFE)) - 2 * CHIP_PAD
YELLOW, INK, BOARD = (255, 221, 0), (20, 20, 20), (30, 52, 42)


def chip_text(display: str) -> str:
    return f"think: {display}"


def _font(path: str, size: int, _c={}):
    if (path, size) not in _c:
        _c[(path, size)] = ImageFont.truetype(path, size)
    return _c[(path, size)]


def chip_size(display: str) -> int | None:
    """Largest font size at which the character's name fits the chip (line 2; line 1 is a small "think:"). None = too long for a chip."""
    return next((s for s in CHIP_SIZES if _font(NAME_FONT, s).getlength(display) <= CHIP_MAX_W), None)


def _cover(img: Image.Image, w: int, h: int) -> Image.Image:
    s = max(w / img.width, h / img.height)
    img = img.resize((max(w, round(img.width * s)), max(h, round(img.height * s))), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def _emoji(icon: str, size: int) -> Image.Image:
    """The icon as an RGBA image cropped to its pixels."""
    lay = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
    ImageDraw.Draw(lay).text((size, size), icon, font=_font(EMOJI_FONT, size), embedded_color=True, anchor="mm")
    box = lay.getbbox()
    return lay.crop(box) if box else lay


def _board() -> Image.Image:
    """Chalkboard panel for a card without a photo: dark green with a soft vignette and a chalk rim."""
    im = Image.new("RGB", (CARD_W, CARD_H), BOARD)
    glow = Image.new("L", (CARD_W, CARD_H), 0)
    ImageDraw.Draw(glow).ellipse([-CARD_W * 0.2, -CARD_H * 0.3, CARD_W * 1.2, CARD_H * 1.1], fill=70)
    im.paste(Image.new("RGB", (CARD_W, CARD_H), (62, 92, 76)), (0, 0), glow.filter(ImageFilter.GaussianBlur(90)))
    d = ImageDraw.Draw(im)
    m = int(CARD_W * SAFE) - 8
    d.rounded_rectangle([m, m, CARD_W - m, CARD_H - m], radius=26, outline=(214, 224, 206), width=5)
    return im


ART_H = 0.74                                       # a generated drawing fills the top 74 % of the card; the chip sits on the board below


def _art_layer(art: str | Path) -> Image.Image:
    """The generated chalk drawing across the top of the card, fading into the blackboard colour of its own bottom edge."""
    src = Image.open(art).convert("RGB")
    h = int(CARD_H * ART_H)
    top = _cover(src, CARD_W, h)
    def mean(box):
        return top.crop(box).resize((1, 1), Image.LANCZOS).getpixel((0, 0))
    def board_like(c):                                          # dark green-black, not the wooden frame or ledge some drawings include
        return c[1] >= c[0] and c[1] >= c[2] - 6 and sum(c) / 3 < 110
    samples = [mean((int(CARD_W * .3), h - 6, int(CARD_W * .7), h)), mean((int(CARD_W * .1), int(h * .4), int(CARD_W * .2), int(h * .6))),
               mean((int(CARD_W * .8), int(h * .4), int(CARD_W * .9), int(h * .6)))]
    edge = next((c for c in samples if board_like(c)), BOARD)
    im = Image.new("RGB", (CARD_W, CARD_H), edge)
    fade = Image.new("L", (CARD_W, h), 255)
    fd = ImageDraw.Draw(fade)
    band = 70
    for i in range(band):
        fd.line([(0, h - band + i), (CARD_W, h - band + i)], fill=int(255 * (1 - i / band)))
    im.paste(top, (0, 0), fade)
    return im


STILLS = Path(__file__).resolve().parent.parent / "assets" / "a2_stills"      # the human's own pictures of famous characters


def still_for(display: str) -> Path | None:
    """The human's picture of this character (assets/a2_stills/<name>.jpg|png|webp, name lowercase with dashes), or None."""
    import re
    slug = re.sub(r"[^a-z0-9]+", "-", display.lower()).strip("-")
    slug = slug[4:] if slug.startswith("the-") else slug
    for stem in dict.fromkeys((slug, "the-" + slug)):
        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            f = STILLS / (stem + ext)
            if f.exists():
                return f
    return None


def make_still_card(still: str | Path, out: Path) -> Path:
    """The reference-Short card: the character's picture alone, cover-cropped to the slot (no chip, no badge; the word is printed above it)."""
    im = _cover(Image.open(still).convert("RGB"), CARD_W, CARD_H)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "JPEG", quality=92)
    return out


def make_card(display: str, icon: str, photo: str | Path | None, out: Path, art: str | Path | None = None) -> Path:
    """Draw one card and save it as a JPEG; returns the path. art = a generated chalk drawing (wins over photo, no icon badge: the drawing
    tells the story); photo = a licensed photo with an icon badge; neither = the chalkboard version with a big icon."""
    if art:
        im = _art_layer(art)
        d = ImageDraw.Draw(im)
    elif photo:
        im = _cover(Image.open(photo).convert("RGB"), CARD_W, CARD_H)
        im = ImageEnhance.Color(im).enhance(1.08)
        shade = Image.new("L", (CARD_W, CARD_H), 0)                     # darken the bottom so the chip reads on any photo
        sd = ImageDraw.Draw(shade)
        for y in range(CARD_H // 2, CARD_H):
            sd.line([(0, y), (CARD_W, y)], fill=int(150 * ((y - CARD_H / 2) / (CARD_H / 2)) ** 1.6))
        im.paste(Image.new("RGB", (CARD_W, CARD_H), (0, 0, 0)), (0, 0), shade)
        badge = _emoji(icon, 110)
        r = 88
        cx, cy = int(CARD_W * SAFE) + r + 6, int(CARD_H * SAFE) + r + 6
        d = ImageDraw.Draw(im)
        d.ellipse([cx - r + 4, cy - r + 6, cx + r + 4, cy + r + 6], fill=(0, 0, 0))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(250, 248, 238), outline=YELLOW, width=6)
        im.paste(badge, (cx - badge.width // 2, cy - badge.height // 2), badge)
    else:
        im = _board()
        big = _emoji(icon, 330)
        im.paste(big, ((CARD_W - big.width) // 2, int(CARD_H * 0.38) - big.height // 2), big)
        d = ImageDraw.Draw(im)
    # the chip: a small "think:" over the character's name, exactly as written in the allowlist
    size = chip_size(display) or CHIP_SIZES[-1]
    f, ft = _font(NAME_FONT, size), _font(NAME_FONT, THINK_SIZE)
    tw = max(f.getlength(display), ft.getlength("think:"))
    ch = int(THINK_SIZE * 1.15 + size * 1.2 + 22)
    bottom = CARD_H - int(CARD_H * SAFE) - 10
    x0, x1 = (CARD_W - tw) / 2 - CHIP_PAD, (CARD_W + tw) / 2 + CHIP_PAD
    d.rounded_rectangle([x0 + 5, bottom - ch + 7, x1 + 5, bottom + 7], radius=30, fill=(0, 0, 0))
    d.rounded_rectangle([x0, bottom - ch, x1, bottom], radius=30, fill=YELLOW, outline=(255, 255, 255), width=4)
    d.text((CARD_W / 2, bottom - ch + 10), "think:", font=ft, fill=(70, 60, 20), anchor="mt")
    d.text((CARD_W / 2, bottom - 12), display, font=f, fill=INK, anchor="mb")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "JPEG", quality=92)
    return out
