"""Draw favicon.ico and logo-64.png (exe + tray icon) to match logo.svg: python make_icons.py  (needs Pillow, which build.bat installs)."""
from PIL import Image, ImageDraw

S = 8                      # draw 8x bigger than 64 px, then shrink: smooth edges
W = 64 * S
img = Image.new("RGBA", (W, W))
grad = Image.new("RGBA", (W, W))
stops = [(0, (0x3a, 0x3f, 0x52)), (1, (0x0b, 0x0d, 0x12))]
px = grad.load()
for y in range(W):
    for x in range(W):
        t = (x + y) / (2 * W - 2)               # diagonal, top-left to bottom-right
        (a, ca), (b, cb) = next((stops[i], stops[i + 1]) for i in range(len(stops) - 1) if t <= stops[i + 1][0])
        f = (t - a) / (b - a)
        px[x, y] = tuple(round(ca[i] + (cb[i] - ca[i]) * f) for i in range(3)) + (255,)
mask = Image.new("L", (W, W))
ImageDraw.Draw(mask).rounded_rectangle((0, 0, W - 1, W - 1), 10 * S, fill=255)
img.paste(grad, (0, 0), mask)
d = ImageDraw.Draw(img)
ink, s = (0x23, 0x26, 0x2f), lambda *v: [round(n * S) for n in v]
circle = lambda cx, cy, r, **kw: d.ellipse(s(cx - r, cy - r, cx + r, cy + r), **kw)
circle(25.5, 39.5, 20.7, fill=ink)
circle(25.5, 39.5, 17.3, fill=(0xff, 0xf3, 0x5c))
for cx in (18.8, 32.2):
    circle(cx, 35.5, 2.7, fill=ink)
for cx in (17.6, 33.4):
    circle(cx, 41.8, 2.8, fill=(0xff, 0x91, 0x7d))
d.arc(s(20.5, 41.4, 30.5, 48.4), 25, 155, fill=ink, width=round(3 * S))
tick = [(30.5, 22.5), (40, 29.8), (54, 7.5)]
for width, colour in ((12, ink), (6.6, (0x9c, 0xf0, 0x3f))):
    d.line([tuple(s(*p)) for p in tick], fill=colour, width=round(width * S), joint="curve")
    for p in tick:
        circle(*p, width / 2, fill=colour)
big = img.resize((256, 256), Image.LANCZOS)
big.save("favicon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.resize((64, 64), Image.LANCZOS).save("logo-64.png")
big.save("logo-readme.png")                      # the README header
print("made favicon.ico and logo-64.png")
