"""The mouse body: a shaded top view computed from its real dimensions
(125 x 63.5 x 40 mm).

The outline and side profile below describe a height field, which is lit once
per finish in pure Python and cached. No image assets and no new dependencies.
All coordinates are millimetres: x = 0 on the centre line, y = 0 at the nose.
"""

from __future__ import annotations

import math
from bisect import bisect_right

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath

LENGTH = 125.0
X0, Y0 = 34.0, -1.0              # canvas origin: covers -34..34 x -1..126 mm
CW, CH = 2 * X0, 127.0

# right half of the outline, nose to tail: (half width, distance from nose)
OUTLINE = (
    (0.0, 0.0), (9.0, 0.7), (16.8, 2.6), (22.4, 6.2), (27.0, 11.6), (29.2, 16.5),
    (30.5, 24.0), (30.7, 33.0), (30.3, 42.0), (29.6, 54.0), (29.3, 65.0),
    (30.0, 75.0), (31.2, 84.0), (31.75, 91.0), (31.3, 97.0), (29.9, 103.5),
    (27.2, 109.5), (22.6, 115.8), (16.0, 121.0), (8.2, 124.1), (0.0, 125.0),
)
# height above the desk along the centre line: (distance from nose, height)
PROFILE = ((0, 17.0), (5, 22.0), (14, 26.0), (27, 31.0), (42, 35.6), (57, 38.8),
           (72, 40.0), (86, 38.4), (99, 34.0), (110, 28.0), (119, 20.0), (125, 9.0))

PLATE_END = 55.6                 # where the two main buttons stop
PLATE_SIDE = ((27.6, 10.0), (26.9, 17.0), (25.8, 30.0), (24.9, 43.0), (24.4, 52.0))

FINISHES = {
    #            base colour       ambient  key    spec  rim light        AO floor
    "black":   dict(label="Black",   base=(37, 42, 51),    amb=0.34, key=1.02, spec=50, cool=(150, 172, 198), ao=0.50,
                    swatch="#262b33", seam=(0, 0, 0, 215), lip=(255, 255, 255, 34),
                    side=("#8b96a5", "#454d5a", "#222730")),
    "white":   dict(label="White",   base=(206, 211, 219), amb=0.46, key=0.50, spec=24, cool=(70, 82, 96), ao=0.72,
                    swatch="#e3e6ea", seam=(40, 46, 56, 165), lip=(255, 255, 255, 190),
                    side=("#ffffff", "#c9ced6", "#8c939e")),
    "magenta": dict(label="Magenta", base=(172, 34, 106),  amb=0.40, key=0.70, spec=44, cool=(150, 120, 190), ao=0.55,
                    swatch="#c6287b", seam=(40, 0, 24, 200), lip=(255, 200, 232, 70),
                    side=("#ff7cc0", "#b02470", "#5c0f3a")),
    "red":     dict(label="Red",     base=(160, 30, 38),   amb=0.40, key=0.72, spec=42, cool=(190, 130, 130), ao=0.55,
                    swatch="#b8242e", seam=(40, 0, 4, 200), lip=(255, 196, 190, 66),
                    side=("#ff7a70", "#9c1f27", "#4c0c10")),
}
_TEAL = (22, 216, 196)           # accent rim from the right


# ═════════════════════════════ curves ═════════════════════════════


def _bezier_points(pts, closed):
    """Centripetal Catmull-Rom through `pts` as cubic segments (no overshoot)."""
    n = len(pts)
    out = []
    for i in range(n if closed else n - 1):
        p1, p2 = pts[i], pts[(i + 1) % n]
        p0 = pts[(i - 1) % n] if (closed or i > 0) else (2 * p1[0] - p2[0], 2 * p1[1] - p2[1])
        p3 = pts[(i + 2) % n] if (closed or i + 2 < n) else (2 * p2[0] - p1[0], 2 * p2[1] - p1[1])
        d1 = math.dist(p0, p1) ** 0.5 or 1e-6
        d2 = math.dist(p1, p2) ** 0.5 or 1e-6
        d3 = math.dist(p2, p3) ** 0.5 or 1e-6
        c1 = tuple((d1 * d1 * p2[k] - d2 * d2 * p0[k] + (2 * d1 * d1 + 3 * d1 * d2 + d2 * d2) * p1[k])
                   / (3 * d1 * (d1 + d2)) for k in (0, 1))
        c2 = tuple((d3 * d3 * p1[k] - d2 * d2 * p3[k] + (2 * d3 * d3 + 3 * d3 * d2 + d2 * d2) * p2[k])
                   / (3 * d3 * (d3 + d2)) for k in (0, 1))
        out.append((p1, c1, c2, p2))
    return out


def _sample(segments, steps=20):
    pts = []
    for p1, c1, c2, p2 in segments:
        for s in range(steps):
            t = s / steps
            u = 1 - t
            pts.append(tuple(u * u * u * p1[k] + 3 * u * u * t * c1[k] + 3 * u * t * t * c2[k]
                             + t * t * t * p2[k] for k in (0, 1)))
    pts.append(segments[-1][3])
    return pts


def _loop():
    right = list(OUTLINE)
    left = [(-x, y) for x, y in reversed(OUTLINE[1:-1])]
    return right + left


def silhouette() -> QPainterPath:
    segs = _bezier_points(_loop(), closed=True)
    path = QPainterPath(QPointF(*segs[0][0]))
    for _p1, c1, c2, p2 in segs:
        path.cubicTo(QPointF(*c1), QPointF(*c2), QPointF(*p2))
    path.closeSubpath()
    return path


def _table(pairs):
    """Monotone-key lookup with linear interpolation over dense samples."""
    keys = [k for k, _v in pairs]
    vals = [v for _k, v in pairs]

    def at(k):
        i = bisect_right(keys, k)
        if i <= 0:
            return vals[0]
        if i >= len(keys):
            return vals[-1]
        k0, k1 = keys[i - 1], keys[i]
        return vals[i - 1] + (vals[i] - vals[i - 1]) * ((k - k0) / (k1 - k0) if k1 > k0 else 0.0)
    return at


_right = _sample(_bezier_points(_loop(), closed=True)[: len(OUTLINE) - 1], 24)
width_at = _table(sorted(((y, x) for x, y in _right), key=lambda t: t[0]))
height_at = _table(_sample(_bezier_points(list(PROFILE), closed=False), 24))
plate_half_at = _table([(y, x) for x, y in PLATE_SIDE])


# ═════════════════════════════ shading ═════════════════════════════

_cache: dict = {}
_field: dict = {}


def _norm(x, y, z):
    n = math.sqrt(x * x + y * y + z * z)
    return x / n, y / n, z / n


def _normals(ppm):
    """Surface normals of the right half (finish independent, computed once)."""
    if ppm in _field:
        return _field[ppm]
    half = int(round(X0 * ppm))
    rows = int(round(CH * ppm))
    z = []
    for j in range(rows):
        y = Y0 + (j + 0.5) / ppm
        yc = min(max(y, 0.12), LENGTH - 0.12)
        w, h = width_at(yc), height_at(yc)
        n = 3.3 - 0.9 * min(1.0, yc / 100.0)          # flat buttons, rounder palm
        # round the nose and tail over instead of ending in a vertical cut
        nose = min(1.0, yc / 4.5)
        tail = min(1.0, (LENGTH - yc) / 11.0)
        h *= (0.62 + 0.38 * math.sqrt(1 - (1 - nose) ** 2)) * (0.45 + 0.55 * math.sqrt(1 - (1 - tail) ** 2))
        row = [0.0] * (half + 1)
        for i in range(half + 1):
            u = (i + 0.5) / ppm / w
            if u > 0.992:
                u = 0.992
            row[i] = h * (1.0 - u ** n) ** 0.46
        z.append(row)
    k = ppm * 0.5 * 0.92
    normals = []
    for j in range(rows):
        up = z[j - 1] if j else z[0]
        dn = z[j + 1] if j + 1 < rows else z[j]
        row = z[j]
        line = []
        for i in range(half):
            dx = (row[i + 1] - row[i - 1 if i else 0]) * k
            dy = (dn[i] - up[i]) * k
            inv = 1.0 / math.sqrt(dx * dx + dy * dy + 1.0)
            line.append((-dx * inv, -dy * inv, inv, row[i] / 40.0))
        normals.append(line)
    _field[ppm] = (half, rows, normals)
    return _field[ppm]


def shaded(finish: str, ppm: float = 3.4) -> QImage:
    """Fully opaque lit surface on the mm canvas; `compose` cuts the outline."""
    key = (finish, ppm)
    if key in _cache:
        return _cache[key]
    f = FINISHES[finish]
    half, rows, normals = _normals(ppm)
    width = half * 2
    br, bg, bb = f["base"]
    amb, kd, ks, ao0 = f["amb"], f["key"], f["spec"], f["ao"]
    cr, cg, cb = f["cool"]
    tr, tg, tb = _TEAL
    lx, ly, lz = _norm(-0.52, -0.46, 0.72)          # key light, upper left
    hx, hy, hz = _norm(lx, ly, lz + 1.0)
    fx_, fy, fz = _norm(0.72, 0.30, 0.62)           # weak fill, lower right
    light_finish = br + bg + bb > 500
    rim_sign = -1.0 if light_finish else 1.0        # dark bodies catch light, pale ones shade
    buf = bytearray(width * rows * 4)
    for j in range(rows):
        y = Y0 + (j + 0.5) / ppm
        plate = plate_half_at(y) * ppm if y < PLATE_END else -1.0
        base_row = j * width * 4
        for i, (nx, ny, nz, zz) in enumerate(normals[j]):
            tint = 1.075 if i < plate else 1.0
            ao = (ao0 + (1.0 - ao0) * zz) * tint
            r1 = 1.0 - nz
            rim = r1 * r1
            for side in (0, 1):                     # 0 = right half, 1 = mirrored
                sx = -nx if side else nx
                col = half - 1 - i if side else half + i
                d = sx * lx + ny * ly + nz * lz
                if d < 0.0:
                    d = 0.0
                d2 = sx * fx_ + ny * fy + nz * fz
                if d2 < 0.0:
                    d2 = 0.0
                s = sx * hx + ny * hy + nz * hz
                if s > 0.0:
                    s *= s
                    s *= s
                    s2 = s
                    s *= s
                    s *= s
                    gloss = ks * s + ks * 0.22 * s2
                else:
                    gloss = 0.0
                lum = (amb + kd * d + 0.22 * d2) * ao
                # matte grain: hides banding and reads as soft-touch plastic
                grain = (((col * 7349 + j * 9151) ^ (col * j)) & 7) * 0.45 - 1.6
                r = br * lum + gloss + grain
                g = bg * lum + gloss + grain
                b = bb * lum + gloss + grain
                if sx < 0.0:
                    e = rim * (-sx) * 0.92 * rim_sign
                    r += cr * e
                    g += cg * e
                    b += cb * e
                else:
                    e = rim * sx * (0.30 if light_finish else 0.62)
                    r += (tr - r) * e
                    g += (tg - g) * e
                    b += (tb - b) * e
                if ny < 0.0:                        # thin highlight along the nose
                    e = rim * (-ny) * 0.45 * rim_sign
                    r += cr * e
                    g += cg * e
                    b += cb * e
                o = base_row + col * 4
                buf[o] = 255 if b > 255 else (0 if b < 0 else int(b))
                buf[o + 1] = 255 if g > 255 else (0 if g < 0 else int(g))
                buf[o + 2] = 255 if r > 255 else (0 if r < 0 else int(r))
                buf[o + 3] = 255
    img = QImage(bytes(buf), width, rows, width * 4, QImage.Format.Format_ARGB32).copy()
    _cache[key] = img
    return img


def compose(finish: str, body: QPainterPath, ppm: float) -> QImage:
    """The lit body cut to an antialiased outline at `ppm` device pixels per mm."""
    out = QImage(max(1, round(CW * ppm)), max(1, round(CH * ppm)), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.scale(ppm, ppm)
    p.translate(X0, -Y0)
    p.fillPath(body, QColor("#000000"))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.drawImage(QRectF(-X0, Y0, CW, CH), shaded(finish))
    p.end()
    return out


# ═════════════════════════════ soft shadow / glow ═════════════════════════════


def _box(line, r):
    n = len(line)
    acc = [0] * (n + 1)
    for i, v in enumerate(line):
        acc[i + 1] = acc[i] + v
    d = 2 * r + 1
    return [(acc[min(n, i + r + 1)] - acc[max(0, i - r)]) // d for i in range(n)]


def soft(path: QPainterPath, color, blur_mm: float, pad_mm: float = 16.0, ppm: float = 1.5) -> QImage:
    """`path` filled with `color` and blurred (three box passes ≈ Gaussian).
    The image covers the mm canvas grown by `pad_mm` on every side."""
    w, h = int((CW + 2 * pad_mm) * ppm), int((CH + 2 * pad_mm) * ppm)
    mask = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    mask.fill(Qt.GlobalColor.transparent)
    p = QPainter(mask)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(ppm, ppm)
    p.translate(X0 + pad_mm, -Y0 + pad_mm)
    p.fillPath(path, QColor("#000000"))
    p.end()
    ptr = mask.constBits()
    ptr.setsize(mask.sizeInBytes())
    alpha = list(bytes(ptr)[3::4])
    r = max(1, int(round(blur_mm * ppm / 2)))
    rows = [alpha[j * w:(j + 1) * w] for j in range(h)]
    for _ in range(3):
        rows = [_box(row, r) for row in rows]
    cols = [list(c) for c in zip(*rows)]
    for _ in range(3):
        cols = [_box(col, r) for col in cols]
    c = QColor(color)
    cr, cg, cb = c.red(), c.green(), c.blue()
    buf = bytearray(w * h * 4)
    for i, col in enumerate(cols):
        for j, a in enumerate(col):
            if a:
                o = (j * w + i) * 4
                buf[o], buf[o + 1], buf[o + 2], buf[o + 3] = cb * a // 255, cg * a // 255, cr * a // 255, a
    return QImage(bytes(buf), w, h, w * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()
