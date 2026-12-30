"""Draws the logo, a faceted Moebius strip, from its equations: docs/media/logo.svg.

With a file name as argument it also writes a PNG preview there (needs Pillow).
"""
import math
import sys

ALONG, ACROSS = 30, 1
RADIUS, HALF_WIDTH = 1.0, 0.46
TILT, TURN = math.radians(48), math.radians(-35)
LIGHT = (-0.45, -0.55, 0.70)
# from the darkest facet to the brightest
RAMP = [(74, 8, 28), (150, 20, 45), (214, 45, 72), (246, 112, 126), (255, 188, 188)]


def point(i, j):
    u = 2 * math.pi * i / ALONG
    v = HALF_WIDTH * (2 * j / ACROSS - 1)
    r = RADIUS + v * math.cos(u / 2)
    x, y, z = r * math.cos(u), r * math.sin(u), v * math.sin(u / 2)
    x, y = x * math.cos(TURN) - y * math.sin(TURN), x * math.sin(TURN) + y * math.cos(TURN)
    return x, y * math.cos(TILT) - z * math.sin(TILT), y * math.sin(TILT) + z * math.cos(TILT)


def shade(a, b, c, around):
    """A colour that flows once around the strip, with a touch of light to separate the facets."""
    ux, uy, uz = (b[k] - a[k] for k in range(3))
    vx, vy, vz = (c[k] - a[k] for k in range(3))
    n = (uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
    length = math.sqrt(sum(k * k for k in n))
    lit = abs(sum(n[k] * LIGHT[k] for k in range(3))) / length  # one-sided surface: no back face
    at = 0.5 - 0.42 * math.cos(2 * math.pi * around - 0.9) + 0.22 * (lit - 0.6)
    at = min(max(at, 0.0), 0.999) * (len(RAMP) - 1)
    low, t = int(at), at - int(at)
    return tuple(round(RAMP[low][k] * (1 - t) + RAMP[low + 1][k] * t) for k in range(3))


def facets():
    found = []
    for i in range(ALONG):
        for j in range(ACROSS):
            a, b, c, d = point(i, j), point(i + 1, j), point(i + 1, j + 1), point(i, j + 1)
            for half, triangle in enumerate(((a, b, c), (a, c, d))):
                around = (i + 0.3 + 0.4 * half) / ALONG
                found.append((sum(p[2] for p in triangle) / 3, triangle, shade(*triangle, around)))
    return sorted(found, key=lambda f: f[0])  # far ones first


def main():
    size = 400
    drawn = facets()
    xs = [p[0] for _, t, _ in drawn for p in t]
    ys = [p[1] for _, t, _ in drawn for p in t]
    scale = (size - 16) / max(max(xs) - min(xs), max(ys) - min(ys))
    height = round((max(ys) - min(ys)) * scale) + 16

    def place(p, k=1):
        return ((p[0] - min(xs)) * scale + 8) * k, ((max(ys) - p[1]) * scale + 8) * k

    lines = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {height}" width="{size}" height="{height}">']
    for _, triangle, (r, g, b) in drawn:
        corners = " ".join("{:.1f},{:.1f}".format(*place(p)) for p in triangle)
        lines.append(f'<polygon points="{corners}" fill="#{r:02x}{g:02x}{b:02x}" stroke="#fff" '
                     'stroke-width="1.4" stroke-linejoin="round"/>')
    with open("docs/media/logo.svg", "w") as f:
        f.write("\n".join(lines + ["</svg>", ""]))
    if len(sys.argv) > 1:
        from PIL import Image, ImageDraw

        picture = Image.new("RGB", (size * 3, height * 3), "white")
        draw = ImageDraw.Draw(picture)
        for _, triangle, color in drawn:
            draw.polygon([place(p, 3) for p in triangle], fill=color, outline="white", width=4)
        picture.resize((size * 2, height * 2), Image.LANCZOS).save(sys.argv[1])


if __name__ == "__main__":
    main()
