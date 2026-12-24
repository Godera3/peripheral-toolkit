"""The headset, painted entirely in code (no raster assets).

Geometry is in millimetres, +y down, origin between the two cups. The design
follows the Barracuda X Chroma's published layout: oblong oval earcups with a
matte outer plate, a backlit emblem in the centre and an RGB light ring around
the edge, swivelling yokes on adjustable sliders, a padded top band, and a
detachable cardioid boom on the LEFT cup. The emblem is a plain audio-bar glyph,
not the manufacturer's mark.

Static art is baked once per scale: the plates are lit per pixel from a height
field (bevel, dome, recessed light channel), the band/sliders/mic are shaded
vector. Everything that depends on the Chroma colour (bloom, spill, ring core,
emblem) is drawn live over the baked layers, so recolouring never re-bakes.
"""

from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPainterPathStroker,
    QPen, QPixmap, QPolygonF, QRadialGradient,
)
from PyQt6.QtWidgets import QGraphicsBlurEffect, QGraphicsPixmapItem, QGraphicsScene

from . import fx
from .theme import ACCENT_HI, mix, qc

# ═════════════════════════════ dimensions (mm) ═════════════════════════════
CUP_X, CUP_Y = 88.0, 36.0            # cup centres at (±CUP_X, CUP_Y)
A, B, N, TAPER = 36.5, 47.0, 2.45, 0.05   # plate: half width, half height, superellipse power, top-heavy taper
RING_D = 7.6                          # light ring sits this far inside the plate edge
ARCH_RX, ARCH_RY, ARCH_CY, ARCH_M = 88.0, 74.0, -46.0, 2.5
BAND_W = 14.0
LED_POS = (-66.0, CUP_Y + 38.0)       # status LED, left cup, lower rim (cup-local added below)
EMB_BARS = (0.42, 0.72, 1.0, 0.72, 0.42)
EMB_W, EMB_GAP, EMB_H = 2.7, 2.0, 25.0

BOUNDS = QRectF(-134.0, -134.0, 268.0, 262.0)

# The headset's own materials (matte black plastics). Deliberately outside the UI tokens: this is the
# product being drawn, not interface chrome. Everything interface-coloured comes from theme.py.
PL_EDGE, PL_BODY, PL_HI, PL_SPEC = "#070908", "#171d1b", "#2f3a36", "#56655f"


def _sgn(v):
    return 1.0 if v >= 0 else -1.0


def _edge_pt(theta: float):
    c, s = math.cos(theta), math.sin(theta)
    y = B * _sgn(s) * abs(s) ** (2.0 / N)
    a = A * (1.0 - TAPER * (y / B))
    x = a * _sgn(c) * abs(c) ** (2.0 / N)
    return x, y


def _poly(pts) -> QPainterPath:
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(x, y) for x, y in pts] + [QPointF(*pts[0])]))
    return path


def outline_pts(grow: float = 0.0, steps: int = 260):
    pts = []
    for i in range(steps):
        x, y = _edge_pt(2.0 * math.pi * i / steps)
        r = math.hypot(x, y)
        k = (r + grow) / r
        pts.append((x * k, y * k))
    return pts


def ring_pts(inset: float = RING_D, steps: int = 260):
    pts = []
    for i in range(steps):
        x, y = _edge_pt(2.0 * math.pi * i / steps)
        r = math.hypot(x, y)
        k = (r - inset) / r
        pts.append((x * k, y * k))
    return pts


def blur_image(img: QImage, radius_px: float) -> QImage:
    """Gaussian-ish blur through a throw-away graphics scene (C++ speed, no widget)."""
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(QPixmap.fromImage(img))
    eff = QGraphicsBlurEffect()
    eff.setBlurRadius(radius_px)
    eff.setBlurHints(QGraphicsBlurEffect.BlurHint.QualityHint)
    item.setGraphicsEffect(eff)
    scene.addItem(item)
    out = QImage(img.size(), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    scene.render(p, QRectF(out.rect()), QRectF(img.rect()))
    p.end()
    return out


def tint(mask: QImage, color) -> QPixmap:
    """An alpha mask filled with `color`."""
    out = QImage(mask.size(), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(QColor(color))
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    p.drawImage(0, 0, mask)
    p.end()
    return QPixmap.fromImage(out)


class HeadsetArt:
    def __init__(self):
        self.ppm = 0.0
        self.back = None              # (QImage, QRectF mm)
        self.plate = None             # (QImage, QRectF mm cup-local)
        self.masks = {}               # name -> (QImage alpha mask, QRectF mm cup-local)
        self._tinted = {}
        self.outline = outline_pts()
        self.ring = ring_pts()
        self.cup_path = _poly(self.outline)
        self.ring_path = _poly(self.ring)

    # ───────────────────── geometry shared with hit-testing ─────────────────────
    def cup_world(self, side: int) -> QPainterPath:
        return self.cup_path.translated(side * CUP_X, CUP_Y)

    def arch_pts(self, off: float = 0.0, t0: float = 0.0, t1: float = math.pi, steps: int = 90):
        """Arch centreline (offset `off` mm toward the inside), left end to right end."""
        pts = []
        for i in range(steps + 1):
            t = math.pi - (math.pi - 0.0) * i / steps
            if not (t0 <= t <= t1):
                continue
            c, s = math.cos(t), math.sin(t)
            x = ARCH_RX * _sgn(c) * abs(c) ** (2.0 / ARCH_M)
            y = ARCH_CY - ARCH_RY * abs(s) ** (2.0 / ARCH_M)
            pts.append((x, y, t))
        out = []
        for k, (x, y, t) in enumerate(pts):
            if off:
                xa, ya, _ = pts[max(0, k - 1)]
                xb, yb, _ = pts[min(len(pts) - 1, k + 1)]
                tx, ty = xb - xa, yb - ya
                n = math.hypot(tx, ty) or 1.0
                nx, ny = ty / n, -tx / n          # candidate normal
                if nx * (0 - x) + ny * (ARCH_CY - y) < 0:
                    nx, ny = -nx, -ny              # make it point inward
                x, y = x + nx * off, y + ny * off
            out.append((x, y))
        return out

    def arch_path(self, off: float = 0.0, t0: float = 0.0, t1: float = math.pi) -> QPainterPath:
        pts = self.arch_pts(off, t0, t1)
        path = QPainterPath(QPointF(*pts[0]))
        for x, y in pts[1:]:
            path.lineTo(x, y)
        return path

    def mic_path(self) -> QPainterPath:
        x0, y0 = -CUP_X + 13.0, CUP_Y + B - 8.0
        path = QPainterPath(QPointF(x0, y0))
        path.cubicTo(QPointF(x0 + 2, y0 + 30), QPointF(x0 + 16, y0 + 40), QPointF(x0 + 34, y0 + 36))
        return path

    def mic_capsule(self) -> QRectF:
        return QRectF(-CUP_X + 13.0 + 30.0, CUP_Y + B - 8.0 + 31.0, 32.0, 10.4)

    def led_world(self) -> QPointF:
        return QPointF(-CUP_X + 16.5, CUP_Y + B - 8.8)

    def zones(self) -> dict:
        stroker = QPainterPathStroker()
        stroker.setWidth(BAND_W + 8)
        band = stroker.createStroke(self.arch_path())
        mic = QPainterPath()
        mic.addRoundedRect(self.mic_capsule().adjusted(-3, -3, 3, 3), 5, 5)
        st = QPainterPathStroker()
        st.setWidth(8)
        mic = mic.united(st.createStroke(self.mic_path().translated(0, 0)))
        led = QPainterPath()
        led.addEllipse(self.led_world(), 6.0, 6.0)
        return {"led": led, "mic": mic, "cup_l": self.cup_world(-1), "cup_r": self.cup_world(1), "band": band}

    # ───────────────────── baking ─────────────────────
    def bake(self, ppm: float):
        if abs(ppm - self.ppm) < 1e-6 and self.back is not None:
            return
        self.ppm = ppm
        self._tinted.clear()
        self.plate = self._bake_plate(ppm)
        self.back = self._bake_back(ppm)
        self._bake_masks()

    # plate: height field, lit per pixel
    def _bake_plate(self, ppm: float):
        pad = 1.6
        x0, x1 = -A * 1.06 - pad, A * 1.06 + pad
        y0, y1 = -B - pad, B + pad
        w, h = int(round((x1 - x0) * ppm)), int(round((y1 - y0) * ppm))
        R1, H1, DOME = 5.2, 3.6, 3.4
        DC, GW, CD = RING_D, 1.55, 1.15
        ER, ED = 14.0, 0.7
        invN = 1.0 / N
        Z = [[0.0] * w for _ in range(h)]
        CH = [[0.0] * w for _ in range(h)]       # channel/emblem "glass" amount
        AOg = [[1.0] * w for _ in range(h)]
        sqrt, cos, pi = math.sqrt, math.cos, math.pi
        for j in range(h):
            y = y0 + (j + 0.5) / ppm
            yn = y / B
            ay = abs(yn)
            if ay >= 1.0:
                continue
            a = A * (1.0 - TAPER * yn)
            ty = ay ** N
            zr, cr, ar = Z[j], CH[j], AOg[j]
            for i in range(w):
                x = x0 + (i + 0.5) / ppm
                q = abs(x / a) ** N + ty
                if q >= 1.0:
                    continue
                rho = q ** invN
                r = sqrt(x * x + y * y)
                d = r * (1.0 / rho - 1.0) if rho > 1e-6 else 99.0
                if d < R1:
                    t = (R1 - d) / R1
                    base = H1 * sqrt(1.0 - t * t)
                else:
                    base = H1
                hgt = base + DOME * (1.0 - rho * rho)
                g = abs(d - DC)
                glass = 0.0
                if g < GW:
                    cs = 0.5 + 0.5 * cos(pi * g / GW)
                    hgt -= CD * cs
                    glass = cs
                if g < GW * 2.6:
                    ar[i] = 1.0 - 0.34 * (0.5 + 0.5 * cos(pi * min(1.0, g / (GW * 2.6))))
                e = r / ER
                if e < 1.1:
                    es = fx.smoothstep(1.1, 0.92, e)
                    hgt -= ED * es
                    glass = max(glass, es)
                    ar[i] = min(ar[i], 1.0 - 0.18 * es)
                zr[i] = hgt
                cr[i] = glass
        k = ppm * 0.5 * 2.3                        # slope scale (exaggerated: matte plastic needs the relief to read)
        lx, ly, lz = _unit(-0.56, -0.62, 0.55)
        fx_, fy, fz = _unit(0.70, 0.36, 0.62)
        hx_, hy_, hz_ = _unit(lx, ly, lz + 1.0)
        buf = bytearray(w * h * 4)
        br, bg, bb = 22.0, 26.0, 25.0
        cr_, cg_, cb_ = 96.0, 122.0, 112.0       # cool rim light
        for j in range(h):
            up = Z[j - 1] if j else Z[0]
            dn = Z[j + 1] if j + 1 < h else Z[j]
            row, crow, arow = Z[j], CH[j], AOg[j]
            o = j * w * 4
            for i in range(w):
                dx = (row[i + 1 if i + 1 < w else i] - row[i - 1 if i else 0]) * k
                dy = (dn[i] - up[i]) * k
                inv = 1.0 / sqrt(dx * dx + dy * dy + 1.0)
                nx, ny, nz = -dx * inv, -dy * inv, inv
                dl = nx * lx + ny * ly + nz * lz
                if dl < 0.0:
                    dl = 0.0
                df = nx * fx_ + ny * fy + nz * fz
                if df < 0.0:
                    df = 0.0
                s = nx * hx_ + ny * hy_ + nz * hz_
                gl = crow[i]
                spec = 0.0
                if s > 0.0:
                    s2 = s * s
                    s4 = s2 * s2
                    s8 = s4 * s4
                    s16 = s8 * s8
                    spec = s16 * s8 * (70.0 + 90.0 * gl) + s8 * (15.0 + 20.0 * gl) + s4 * 3.5
                ao = arow[i]
                lum = (0.34 + 1.02 * dl + 0.20 * df) * ao
                alb = 1.0 - 0.62 * gl                   # the light channel / emblem well is dark glass
                grain = (((i * 7349 + j * 9151) ^ (i * j)) & 7) * 0.4 - 1.4
                rim = (1.0 - nz) ** 2 * (0.55 if nx < 0 or ny < 0 else 0.14)
                r_ = br * alb * lum + spec + grain + cr_ * rim
                g_ = bg * alb * lum + spec + grain + cg_ * rim
                b_ = bb * alb * lum + spec + grain + cb_ * rim
                p = o + i * 4
                buf[p] = 255 if b_ > 255 else (0 if b_ < 0 else int(b_))
                buf[p + 1] = 255 if g_ > 255 else (0 if g_ < 0 else int(g_))
                buf[p + 2] = 255 if r_ > 255 else (0 if r_ < 0 else int(r_))
                buf[p + 3] = 255
        shaded = QImage(bytes(buf), w, h, w * 4, QImage.Format.Format_ARGB32).copy()
        out = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        out.fill(Qt.GlobalColor.transparent)
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(ppm, ppm)
        p.translate(-x0, -y0)
        p.fillPath(self.cup_path, QColor("#000000"))
        p.resetTransform()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.drawImage(0, 0, shaded)
        p.end()
        return out, QRectF(x0, y0, x1 - x0, y1 - y0)

    # back layer: band, pad, sliders, hinges, cup walls/cushions, mic
    def _bake_back(self, ppm: float):
        r = BOUNDS
        img = QImage(int(r.width() * ppm), int(r.height() * ppm), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.scale(ppm, ppm)
        p.translate(-r.left(), -r.top())
        self._paint_back(p)
        p.end()
        return img, QRectF(r)

    @staticmethod
    def _tube(p, path, w, off=(-0.9, -1.3), edge=PL_EDGE, body=PL_BODY, hi=PL_HI, spec=PL_SPEC, spec_a=170):
        layers = (
            (w, edge, (0, 0)),
            (w * 0.88, mix(edge, body, 0.55), (off[0] * 0.15, off[1] * 0.15)),
            (w * 0.72, body, (off[0] * 0.3, off[1] * 0.3)),
            (w * 0.50, mix(body, hi, 0.55), (off[0] * 0.6, off[1] * 0.6)),
            (w * 0.26, hi, off),
            (w * 0.08, qc(spec, spec_a), (off[0] * 1.3, off[1] * 1.3)),
        )
        for width, col, (dx, dy) in layers:
            p.save()
            p.translate(dx, dy)
            pen = QPen(QColor(col), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.restore()

    def _paint_back(self, p: QPainter):
        # ── headband tube ──
        arch = self.arch_path()
        # soft shadow the band casts on the void behind it keeps the silhouette crisp
        self._tube(p, arch, BAND_W)
        # ── padded top band: wider, softer, stitched ──
        pad = self.arch_path(off=10.5, t0=math.pi * 0.27, t1=math.pi * 0.73)
        self._tube(p, pad, 15.0, edge="#0b0f0e", body="#1c2523", hi="#2d3a36", spec="#5b6c65", spec_a=70)
        stitch = self.arch_path(off=10.5, t0=math.pi * 0.29, t1=math.pi * 0.71)
        pen = QPen(qc("#9fb3aa", 46), 0.45, Qt.PenStyle.CustomDashLine)
        pen.setDashPattern([3.2, 2.4])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(stitch.translated(0, 3.6))
        p.drawPath(stitch.translated(0, -3.6))
        # ── sliders, housings, hinges ──
        for s in (-1, 1):
            cx = s * CUP_X
            self._slider(p, cx)
        # ── cups: shadow, wall, cushion ──
        for s in (-1, 1):
            self._cup_body(p, s)
        # ── mic boom + capsule (behind the plate where it enters the cup) ──
        self._mic(p)

    def _slider(self, p, cx):
        y_top, y_bot = ARCH_CY + 4.0, CUP_Y - B + 6.0
        # housing cap on the band end
        hous = QRectF(cx - 8.6, ARCH_CY - 8.0, 17.2, 18.0)
        g = QLinearGradient(hous.left(), 0, hous.right(), 0)
        for t, c in ((0, "#0a0d0c"), (0.30, "#2b3633"), (0.62, "#161c1a"), (1, "#080a0a")):
            g.setColorAt(t, QColor(c))
        p.setPen(QPen(QColor("#050706"), 0.5))
        p.setBrush(QBrush(g))
        p.drawRoundedRect(hous, 4.2, 4.2)
        # brushed rod
        rod = QRectF(cx - 4.9, y_top, 9.8, y_bot - y_top)
        g = QLinearGradient(rod.left(), 0, rod.right(), 0)
        for t, c in ((0, "#0f1312"), (0.26, "#46524d"), (0.46, "#27302d"), (0.8, "#161b1a"), (1, "#0b0e0d")):
            g.setColorAt(t, QColor(c))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawRect(rod)
        p.setPen(QPen(qc("#cfe0d8", 52), 0.35))
        y = rod.top() + 3.0
        while y < rod.bottom() - 1.5:
            p.drawLine(QPointF(cx + 0.4, y), QPointF(cx + 3.8, y))
            y += 3.4
        sh = QLinearGradient(0, rod.top(), 0, rod.top() + 6)
        sh.setColorAt(0, qc("#000000", 150))
        sh.setColorAt(1, qc("#000000", 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(sh))
        p.drawRect(QRectF(rod.left(), rod.top(), rod.width(), 6))
        # yoke block above the cup
        yk = QRectF(cx - 10.5, CUP_Y - B - 8.0, 21.0, 15.0)
        g = QLinearGradient(yk.left(), yk.top(), yk.right(), yk.bottom())
        for t, c in ((0, "#2c3733"), (0.5, "#151a19"), (1, "#080a0a")):
            g.setColorAt(t, QColor(c))
        p.setPen(QPen(QColor("#050706"), 0.5))
        p.setBrush(QBrush(g))
        p.drawRoundedRect(yk, 4.8, 4.8)
        p.setPen(QPen(qc("#cfe0d8", 60), 0.5))
        p.drawLine(QPointF(yk.left() + 4.5, yk.top() + 1.0), QPointF(yk.right() - 5.5, yk.top() + 1.0))

    def _cup_body(self, p, s):
        cx, cy = s * CUP_X, CUP_Y
        # contact shadow on the yoke and band
        for width, alpha in ((22, 22), (14, 34), (7, 56)):
            p.setPen(QPen(qc("#000000", alpha), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(self.cup_path.translated(cx + 1.6, cy + 2.4))
        # cushion peeking out on the inner side (memory foam under mesh)
        cush = _poly(outline_pts(grow=1.4)).translated(cx - s * 5.4, cy + 1.2)
        g = QLinearGradient(cx - s * 44, cy - 20, cx + s * 4, cy + 40)
        g.setColorAt(0, QColor("#1b2321"))
        g.setColorAt(1, QColor("#0a0d0c"))
        p.setPen(QPen(QColor("#050706"), 0.5))
        p.setBrush(QBrush(g))
        p.drawPath(cush)
        mesh = QBrush(qc("#b9cbc3", 14), Qt.BrushStyle.DiagCrossPattern)
        mesh.setTransform(mesh.transform().scale(0.16, 0.16))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(mesh)
        p.drawPath(cush)
        # wall: the cup's thickness, visible along the lower right
        wall = self.cup_path.translated(cx + 2.4, cy + 3.2)
        g = QLinearGradient(cx - 30, cy - 30, cx + 40, cy + 50)
        g.setColorAt(0, QColor("#141a18"))
        g.setColorAt(1, QColor("#050707"))
        p.setPen(QPen(qc("#4a5c55", 90), 0.5))
        p.setBrush(QBrush(g))
        p.drawPath(wall)

    def _mic(self, p):
        boom = self.mic_path()
        self._tube(p, boom, 3.9, off=(-0.35, -0.5), edge="#050706", body="#1a201e", hi="#313d39", spec="#60726a", spec_a=110)
        # flex-arm ribbing
        pen = QPen(qc("#000000", 120), 0.5, Qt.PenStyle.CustomDashLine)
        pen.setDashPattern([0.55, 1.45])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(boom)
        cap = self.mic_capsule()
        g = QLinearGradient(0, cap.top(), 0, cap.bottom())
        for t, c in ((0, "#2d3835"), (0.35, "#161c1a"), (1, "#070909")):
            g.setColorAt(t, QColor(c))
        p.setPen(QPen(QColor("#040505"), 0.5))
        p.setBrush(QBrush(g))
        p.drawRoundedRect(cap, 5.1, 5.1)
        mesh = QBrush(qc("#b9cbc3", 22), Qt.BrushStyle.CrossPattern)
        mesh.setTransform(mesh.transform().scale(0.12, 0.12))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(mesh)
        p.drawRoundedRect(cap.adjusted(1.0, 1.0, -1.0, -1.0), 4.2, 4.2)
        p.setPen(QPen(qc("#cfe0d8", 70), 0.45))
        p.drawLine(QPointF(cap.left() + 4.2, cap.top() + 1.4), QPointF(cap.right() - 4.2, cap.top() + 1.4))
        # collar where the boom meets the capsule
        col = QRectF(cap.left() - 2.2, cap.center().y() - 3.0, 3.6, 6.0)
        p.setPen(QPen(QColor("#040505"), 0.4))
        p.setBrush(QColor("#3a4743"))
        p.drawRoundedRect(col, 1.2, 1.2)

    # glow masks (alpha only), in plate-local mm
    def _bake_masks(self):
        gp = 1.4                                  # glow raster density (px per mm); glows are soft
        pad = 26.0
        rect = QRectF(-A - pad, -B - pad, 2 * (A + pad), 2 * (B + pad))
        w, h = int(rect.width() * gp), int(rect.height() * gp)

        def raster(draw):
            img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.scale(gp, gp)
            p.translate(-rect.left(), -rect.top())
            draw(p)
            p.end()
            return img

        def ring(width):
            def f(p):
                p.setPen(QPen(QColor("#000000"), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(self.ring_path)
            return f

        def bars(p):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#000000"))
            for path in self.emblem_rects():
                p.drawPath(path)

        self.masks["ring_wide"] = (blur_image(raster(ring(5.5)), 9.0 * gp), rect)
        self.masks["ring_tight"] = (blur_image(raster(ring(3.0)), 2.6 * gp), rect)
        self.masks["emb_glow"] = (blur_image(raster(bars), 3.4 * gp), rect)

    def emblem_rects(self):
        out = []
        total = len(EMB_BARS) * EMB_W + (len(EMB_BARS) - 1) * EMB_GAP
        x = -total / 2
        for f in EMB_BARS:
            h = EMB_H * f
            path = QPainterPath()
            path.addRoundedRect(QRectF(x, -h / 2, EMB_W, h), EMB_W / 2, EMB_W / 2)
            out.append(path)
            x += EMB_W + EMB_GAP
        return out

    def tinted(self, name: str, color: QColor) -> QPixmap:
        key = (name, color.rgb())
        pm = self._tinted.get(key)
        if pm is None:
            if len(self._tinted) > 40:
                self._tinted.clear()
            pm = tint(self.masks[name][0], color)
            self._tinted[key] = pm
        return pm

    # ───────────────────── live paint ─────────────────────
    def paint(self, p: QPainter, color: QColor, k: float, breath: float, hover: str = "",
              led: QColor = None):
        """Draw the whole headset into `p` (units = mm). k: lights level 0..1;
        breath: 0..1 breathing phase."""
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        glow = k * (0.78 + 0.22 * breath)
        # backlight: the room takes the colour of the headset
        if glow > 0.01:
            for s in (-1, 1):
                rg = QRadialGradient(QPointF(s * CUP_X, CUP_Y + 4), 104.0)
                rg.setColorAt(0.0, qc(color, int(132 * glow)))
                rg.setColorAt(0.5, qc(color, int(48 * glow)))
                rg.setColorAt(1.0, qc(color, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(rg))
                p.drawEllipse(QPointF(s * CUP_X, CUP_Y + 4), 104.0, 104.0)
        # outer bloom lands on the band and the void, so it is drawn first
        if self.back is not None:
            img, rect = self.back
            p.drawImage(rect, img)
        if glow > 0.01:
            wide = self.tinted("ring_wide", color)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
            for s in (-1, 1):
                r = self.masks["ring_wide"][1].translated(s * CUP_X, CUP_Y)
                p.setOpacity(min(1.0, 1.0 * glow))
                p.drawPixmap(r, wide, QRectF(wide.rect()))
                p.drawPixmap(r, wide, QRectF(wide.rect()))
            p.setOpacity(1.0)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        # plates
        for s in (-1, 1):
            cx, cy = s * CUP_X, CUP_Y
            img, rect = self.plate
            p.drawImage(rect.translated(cx, cy), img)
            hot = hover in (("cup_l",) if s < 0 else ("cup_r",))
            if glow > 0.01:
                p.save()
                p.translate(cx, cy)
                p.setClipPath(self.cup_path)
                tight = self.tinted("ring_tight", color)
                wide = self.tinted("ring_wide", color)
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
                p.setOpacity(min(1.0, 0.55 * glow))
                p.drawPixmap(self.masks["ring_wide"][1], wide, QRectF(wide.rect()))
                p.setOpacity(min(1.0, (0.85 + (0.25 if hot else 0.0)) * glow))
                p.drawPixmap(self.masks["ring_tight"][1], tight, QRectF(tight.rect()))
                p.setOpacity(1.0)
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
                p.restore()
            p.save()
            p.translate(cx, cy)
            self._emission(p, color, glow, hot)
            p.restore()
            if hot:
                p.save()
                p.translate(cx, cy)
                p.setPen(QPen(qc(ACCENT_HI, 120), 0.7))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(self.cup_path)
                p.restore()
        # status LED (left cup, near the mic port)
        if led is not None:
            c = self.led_world()
            rg = QRadialGradient(c, 7.0)
            rg.setColorAt(0, qc(led, 150))
            rg.setColorAt(1, qc(led, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(rg))
            p.drawEllipse(c, 7.0, 7.0)
            p.setBrush(QColor(mix(led, "#ffffff", 0.35)))
            p.drawEllipse(c, 1.35, 1.35)
        if hover in ("band", "mic", "led"):
            z = self.zones()[hover]
            p.setPen(QPen(qc(ACCENT_HI, 120), 0.7))
            p.setBrush(qc(ACCENT_HI, 16))
            p.drawPath(z)

    def _emission(self, p, color, glow, hot):
        # ring core: a hot centre with a coloured body, in the recessed channel
        if glow <= 0.01:
            p.setPen(QPen(QColor("#1b2321"), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(self.ring_path)
            for path in self.emblem_rects():
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#1b2321"))
                p.drawPath(path)
            return
        boost = 1.0 + (0.18 if hot else 0.0)
        body = QColor(color)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(qc(body, int(255 * min(1.0, glow * boost))), 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(self.ring_path)
        p.setPen(QPen(qc(mix(body, "#ffffff", 0.62), int(235 * min(1.0, glow))), 0.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(self.ring_path)
        # emblem bars with their own bloom
        emb = self.tinted("emb_glow", body)
        p.setOpacity(min(1.0, 0.85 * glow))
        p.drawPixmap(self.masks["emb_glow"][1], emb, QRectF(emb.rect()))
        p.setOpacity(1.0)
        p.setPen(Qt.PenStyle.NoPen)
        for path in self.emblem_rects():
            p.setBrush(qc(body, int(255 * min(1.0, glow))))
            p.drawPath(path)
            p.setBrush(qc(mix(body, "#ffffff", 0.55), int(170 * min(1.0, glow))))
            p.drawPath(path.translated(0, 0).intersected(_inner(path)))


def _inner(path: QPainterPath) -> QPainterPath:
    r = path.boundingRect().adjusted(0.65, 0.9, -0.65, -0.9)
    out = QPainterPath()
    out.addRoundedRect(r, r.width() / 2, r.width() / 2)
    return out


def _unit(x, y, z):
    n = math.sqrt(x * x + y * y + z * z)
    return x / n, y / n, z / n
