"""Writes the caption of every animation frame onto it (build/frames/<name>/captions.txt)."""
import glob
import os

from matplotlib import font_manager
from PIL import Image, ImageDraw, ImageFont

FONT = ImageFont.truetype(font_manager.findfont("DejaVu Sans Mono"), 17)


def main():
    for captions in glob.glob("build/frames/*/captions.txt"):
        folder = os.path.dirname(captions)
        for i, text in enumerate(open(captions).read().splitlines()):
            path = f"{folder}/{1000 + i}.png"
            picture = Image.open(path).convert("RGB")
            draw = ImageDraw.Draw(picture)
            y = picture.height - 30
            draw.rectangle([0, y - 6, picture.width, picture.height], fill=(255, 255, 255))
            draw.text((14, y), text, font=FONT, fill=(36, 41, 47))
            picture.save(path)
        os.remove(captions)


if __name__ == "__main__":
    main()
