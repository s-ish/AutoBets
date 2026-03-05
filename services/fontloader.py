# services/fontloader.py
import os
from PIL import ImageFont
from pathlib import Path

# Absolute path to /assets/fonts
BASE_DIR = Path(__file__).resolve().parents[1]
FONTS_DIR = BASE_DIR / "assets" / "fonts"

# Our fonts
REGULAR_FONT = FONTS_DIR / "DevuSans.ttf"
BOLD_FONT = FONTS_DIR / "DevuSans-Bold.ttf"


def load_font(size: int, bold: bool = False):
    """
    Loads DevuSans font from assets/fonts.
    Always reliable on Android & Hosting.
    """

    font_path = BOLD_FONT if bold else REGULAR_FONT

    # Try loading correct font
    try:
        return ImageFont.truetype(str(font_path), size)
    except Exception:
        # If missing, fallback to ANY system font
        fallback_paths = [
            "/system/fonts/Roboto-Regular.ttf",
            "/system/fonts/Roboto-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "arial.ttf",
        ]
        for p in fallback_paths:
            if os.path.exists(p):
                try:
                    return ImageFont.truetype(p, size)
                except:
                    pass

        # Last resort
        return ImageFont.load_default()