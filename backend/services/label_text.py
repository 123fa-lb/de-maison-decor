# DEMAISON_DIMENSION_LOCAL_V4
"""
Measurement-label typesetting for the locally rendered dimension images.

Windows-safe font loading, in this order:
  1. DEMAISON_LABEL_FONT (optional path to a .ttf/.otf chosen by the seller)
  2. the bundled font  backend/assets/fonts/FiraSans-Medium.ttf  (SIL Open Font License, see OFL.txt)
  3. common system fonts (Windows Segoe UI / Arial, Linux DejaVu)
  4. a bundled pre-rendered glyph sheet (backend/assets/fonts/label_glyphs.png + .json). This path needs NO
     FreeType at all, so it still works when Windows Application Control blocks Pillow's `_imagingft` DLL.

Nothing here asks you to disable Windows security. If every option fails, FontUnavailable is raised with a
diagnostic message that says exactly what was tried and how to fix it (usually: reinstall Pillow in the venv).

The renderer returns a tight black-on-transparent mask ("L" image, 255 = ink) for one line of text.
"""

import json
import os
from functools import lru_cache
from pathlib import Path

from PIL import Image

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
BUNDLED_FONT = FONT_DIR / "FiraSans-Medium.ttf"
GLYPH_SHEET = FONT_DIR / "label_glyphs.png"
GLYPH_INDEX = FONT_DIR / "label_glyphs.json"
SYSTEM_FONTS = (
    r"C:\Windows\Fonts\seguisb.ttf", r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
)
# Characters a measurement label may contain (digits, units, separators, diameter / times signs).
LABEL_CHARSET = "".join(chr(c) for c in range(32, 127)) + "\u00d8\u00f8\u00d7\u00b0"


class FontUnavailable(RuntimeError):
    """No usable font: the message explains what was tried."""


class _FreeTypeSetter:
    kind = "truetype"

    def __init__(self, path):
        from PIL import ImageFont
        self.path = str(path)
        ImageFont.truetype(self.path, 40).getbbox("0")     # fails fast if FreeType or the file is broken
        self._font = lru_cache(maxsize=16)(lambda px: ImageFont.truetype(self.path, px))

    def describe(self):
        return f"truetype:{Path(self.path).name}"

    def render(self, text, px):
        from PIL import ImageDraw
        font = self._font(int(px))
        l, t, r, b = font.getbbox(text)
        w, h = max(1, r - l), max(1, b - t)
        img = Image.new("L", (w + 4, h + 4), 0)
        ImageDraw.Draw(img).text((2 - l, 2 - t), text, font=font, fill=255)
        box = img.getbbox()
        return img.crop(box) if box else img


class _GlyphSheetSetter:
    """Pre-rendered glyphs (no FreeType needed). Lines are composed at sheet size and scaled once."""
    kind = "glyph-sheet"

    def __init__(self, sheet=GLYPH_SHEET, index=GLYPH_INDEX):
        meta = json.loads(Path(index).read_text(encoding="utf-8"))
        with Image.open(sheet) as im:
            self.sheet = im.convert("L")
        self.size = int(meta["size"])
        self.ascent = int(meta["ascent"])
        self.line_h = int(meta["line_height"])
        self.glyphs = {ch: tuple(v) for ch, v in meta["glyphs"].items()}

    def describe(self):
        return "glyph-sheet"

    def render(self, text, px):
        chars = [c if c in self.glyphs else "?" for c in str(text)]
        width = sum(self.glyphs[c][6] for c in chars) + 8
        line = Image.new("L", (max(8, int(width)), self.line_h + 8), 0)
        pen = 4
        for c in chars:
            x, y, w, h, xoff, yoff, adv = self.glyphs[c]
            if w and h:
                glyph = self.sheet.crop((x, y, x + w, y + h))
                line.paste(255, (int(pen + xoff), int(4 + yoff)), glyph)
            pen += adv
        box = line.getbbox()
        line = line.crop(box) if box else line
        scale = float(px) / self.size
        return line.resize((max(1, round(line.width * scale)), max(1, round(line.height * scale))),
                           Image.Resampling.LANCZOS)


_ACTIVE = None
_TRIED = []


def reset():
    global _ACTIVE
    _ACTIVE = None
    _TRIED.clear()


def setter():
    """The active typesetter (cached). Raises FontUnavailable with a diagnostic when nothing works."""
    global _ACTIVE
    if _ACTIVE is not None:
        return _ACTIVE
    _TRIED.clear()
    candidates = []
    override = os.getenv("DEMAISON_LABEL_FONT", "").strip()
    if override:
        candidates.append(override)
    candidates.append(str(BUNDLED_FONT))
    candidates.extend(SYSTEM_FONTS)
    if os.getenv("DEMAISON_LABEL_FONT_MODE", "").strip().lower() != "glyph-sheet":
        for path in candidates:
            if not Path(path).is_file():
                continue
            try:
                _ACTIVE = _FreeTypeSetter(path)
                return _ACTIVE
            except Exception as exc:                       # e.g. ImportError: _imagingft blocked on Windows
                _TRIED.append(f"{Path(path).name}: {type(exc).__name__}: {str(exc)[:120]}")
    try:
        _ACTIVE = _GlyphSheetSetter()
        if _TRIED:
            print("[MAISON STUDIO] label font: FreeType fonts unavailable (" + "; ".join(_TRIED[:3]) +
                  "); using the bundled glyph sheet instead", flush=True)
        return _ACTIVE
    except Exception as exc:
        _TRIED.append(f"glyph sheet: {type(exc).__name__}: {str(exc)[:120]}")
    raise FontUnavailable(
        "No font could be loaded for the measurement labels. Tried: " + "; ".join(_TRIED[:6]) +
        ". Fix: reinstall Pillow inside the project's virtual environment (pip install --force-reinstall pillow) "
        "and make sure backend/assets/fonts/ was extracted completely. Windows security does not need to be disabled.")


def diagnostics():
    """Short description of the active font, for logs and headers."""
    try:
        return setter().describe()
    except FontUnavailable as exc:
        return "unavailable: " + str(exc)[:160]


def render(text, px):
    """-> L image, tight around the ink of `text` at roughly `px` font size."""
    return setter().render(text, px)
