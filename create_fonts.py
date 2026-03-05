import os
import urllib.request
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent
FONTS_DIR = BASE_DIR / "assets" / "fonts"
os.makedirs(FONTS_DIR, exist_ok=True)
FONT_SOURCES = {
    "DejaVuSans.ttf": "https://github.com/dejavu-fonts/dejavu-fonts/raw/master/ttf/DejaVuSans.ttf",
    "DejaVuSans-Bold.ttf": "https://github.com/dejavu-fonts/dejavu-fonts/raw/master/ttf/DejaVuSans-Bold.ttf",

    "Inter-Bold.ttf": "https://github.com/rsms/inter/raw/master/fonts/ttf/Inter-Bold.ttf",
}
CUSTOM_FONTS = [
    "DevuSans-Bold.ttf",
]

def download_font(name, url):
    path = FONTS_DIR / name
    try:
        print(f"➡ Downloading {name} ...")
        urllib.request.urlretrieve(url, path)
        print(f"✔ Installed: {name}")
    except Exception as e:
        print(f"✖ Failed to download {name}: {e}")
def main():
    print("\n=== FONT INSTALLER ===\n")
    print(f"Installing fonts into: {FONTS_DIR}\n")
    for custom in CUSTOM_FONTS:
        cpath = FONTS_DIR / custom
        if cpath.exists():
            print(f"✔ Custom font already exists: {custom}")
        else:
            print(f"⚠ Missing custom font (you must upload manually): {custom}")
    for font_name, url in FONT_SOURCES.items():
        fpath = FONTS_DIR / font_name
        if fpath.exists():
            print(f"✔ Already installed: {font_name}")
        else:
            download_font(font_name, url)
    print("\n🎉 Font setup completed!\n")
    print("You may now delete this script or keep it for future installs.\n")
if __name__ == "__main__":
    main()