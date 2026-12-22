"""Generate Android launcher icons (mipmap PNGs) from the shared app icon.

Run before building the APK:  python packaging/make_android_icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

from make_icons import render

RES = Path(__file__).resolve().parent.parent / "android" / "app" / "src" / "main" / "res"
SIZES = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}

if __name__ == "__main__":
    base = render(1024)
    for density, px in SIZES.items():
        out = RES / f"mipmap-{density}"
        out.mkdir(parents=True, exist_ok=True)
        base.resize((px, px), Image.LANCZOS).save(out / "ic_launcher.png")
        mask = Image.new("L", (px, px), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, px - 1, px - 1], fill=255)
        rnd = Image.new("RGBA", (px, px), (0, 0, 0, 0))
        rnd.paste(base.resize((px, px), Image.LANCZOS), (0, 0), mask)
        rnd.save(out / "ic_launcher_round.png")
    print("android icons written to", RES)
