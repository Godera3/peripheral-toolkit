"""Painted icons on a 24×24 grid. Stroke-only, cosmetic pen, tinted by the caller."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF


def _line(path, *pts):
    path.moveTo(QPointF(*pts[0]))
    for pt in pts[1:]:
        path.lineTo(QPointF(*pt))


def _audio(p, c):
    path = QPainterPath()
    for x, k in ((6, 15), (12, 8), (18, 12)):
        _line(path, (x, 4), (x, 20))
        _line(path, (x - 2.6, k), (x + 2.6, k))
    p.drawPath(path)


def _chroma(p, c):
    p.drawArc(QRectF(4, 4, 16, 16), 40 * 16, 280 * 16)
    p.setBrush(c)
    p.drawEllipse(QPointF(12, 12), 2.6, 2.6)
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    _line(path, (18.5, 5.5), (20.5, 3.5))
    _line(path, (20.5, 8), (22.5, 8))
    p.drawPath(path)


def _device(p, c):
    path = QPainterPath()
    path.moveTo(5.2, 14)
    path.arcTo(QRectF(5.2, 3.6, 13.6, 14), 180, -180)
    p.drawPath(path)
    for x in (3.4, 17.6):
        p.drawRoundedRect(QRectF(x, 12.6, 3.0, 6.6), 1.2, 1.2)


def _refresh(p, c):
    p.drawArc(QRectF(4.5, 4.5, 15, 15), 40 * 16, 270 * 16)
    path = QPainterPath()
    _line(path, (16.6, 3.6), (19.6, 6.4), (16.0, 8.0))
    p.drawPath(path)


def _bolt(p, c):
    p.setBrush(c)
    p.drawPolygon(QPolygonF([QPointF(13.5, 2.5), QPointF(6.5, 13.2), QPointF(11.2, 13.2),
                             QPointF(10.0, 21.5), QPointF(17.5, 10.2), QPointF(12.6, 10.2)]))


def _check(p, c):
    path = QPainterPath()
    _line(path, (5, 12.5), (10, 17.5), (19.5, 6.5))
    p.drawPath(path)


def _alert(p, c):
    path = QPainterPath()
    _line(path, (12, 3.6), (21, 19.5), (3, 19.5))
    path.closeSubpath()
    p.drawPath(path)
    _line_path = QPainterPath()
    _line(_line_path, (12, 9.5), (12, 14.2))
    p.drawPath(_line_path)
    p.setBrush(c)
    p.drawEllipse(QPointF(12, 16.9), 0.9, 0.9)


def _plug(p, c):
    path = QPainterPath()
    _line(path, (8, 3.5), (8, 8.5))
    _line(path, (16, 3.5), (16, 8.5))
    p.drawPath(path)
    p.drawRoundedRect(QRectF(5.5, 8.5, 13, 5.5), 1.5, 1.5)
    path = QPainterPath()
    _line(path, (12, 14), (12, 20.5))
    p.drawPath(path)


_ICONS = {"audio": _audio, "chroma": _chroma, "device": _device, "refresh": _refresh,
          "bolt": _bolt, "check": _check, "alert": _alert, "plug": _plug}


def draw_icon(p: QPainter, name: str, rect, color, width: float = 1.7):
    fn = _ICONS.get(name)
    if fn is None:
        return
    rect = QRectF(rect)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(rect.topLeft())
    p.scale(rect.width() / 24.0, rect.height() / 24.0)
    col = QColor(color)
    pen = QPen(col, width)
    pen.setCosmetic(True)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    fn(p, col)
    p.restore()
