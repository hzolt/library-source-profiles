"""Regenerate library_source_profiles/images/icon.png (needs Pillow).

A book with three source switches on its cover: two on, one off.
"""
import os

from PIL import Image, ImageDraw

S = 4                     # supersampling factor
W = 128 * S
OUT = os.path.join(os.path.dirname(__file__), '..', 'library_source_profiles', 'images', 'icon.png')


def box(x0, y0, x1, y1):
    return [int(v * S) for v in (x0, y0, x1, y1)]


img = Image.new('RGBA', (W, W), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
# Book: spine + cover
d.rounded_rectangle(box(14, 8, 114, 120), radius=10 * S, fill=(38, 84, 140, 255))
d.rounded_rectangle(box(26, 8, 114, 120), radius=10 * S, fill=(52, 116, 186, 255))
d.rectangle(box(26, 8, 34, 120), fill=(52, 116, 186, 255))
d.line(box(26, 12, 26, 116), fill=(30, 66, 112, 255), width=2 * S)
# Switches
for i, on in enumerate((True, False, True)):
    y = 28 + i * 30
    track = (88, 196, 120, 255) if on else (176, 186, 198, 255)
    d.rounded_rectangle(box(42, y, 102, y + 22), radius=11 * S, fill=track)
    kx = 80 if on else 42
    d.ellipse(box(kx + 2, y + 2, kx + 20, y + 20), fill=(255, 255, 255, 255))

img.resize((128, 128), Image.LANCZOS).save(OUT, optimize=True)
print('wrote', os.path.normpath(OUT))
