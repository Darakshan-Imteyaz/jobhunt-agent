"""Generate app icons (PNG, .icns, .ico) with Pillow. Run: python packaging/make_icons.py"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).parent / "icons"


def render(size: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad = Image.new("RGBA", (size, size))
    a, b = (124, 108, 255), (34, 195, 166)
    px = grad.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * size)
            px[x, y] = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)) + (255,)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=int(size * 0.23), fill=255)
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    s = size / 64
    w = int(5 * s)
    d.ellipse([16 * s, 16 * s, 40 * s, 40 * s], outline="white", width=w)
    d.line([37 * s, 37 * s, 48 * s, 48 * s], fill="white", width=int(6 * s))
    d.line([22.5 * s, 28.5 * s, 26.5 * s, 32.5 * s, 33.5 * s, 24.5 * s], fill="white", width=int(3.5 * s), joint="curve")
    return img


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    img = render()
    img.save(OUT / "icon.png")
    img.save(OUT / "icon.icns")
    img.save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("icons written to", OUT)
