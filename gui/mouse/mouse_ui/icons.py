"""Vector icons, painted from QPainterPath.

No icon fonts, no emoji, no image files: every glyph is a few lines on a 24x24
grid, stroked in whatever colour the caller passes. `draw_icon(p, name, rect,
color)` is the single entry point.
"""

from __future__ import annotations


from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen

_ICONS = {}


def _icon(name):
    def deco(fn):
        _ICONS[name] = fn
        return fn
    return deco


def _poly(p, pts, close=False):
    path = QPainterPath(QPointF(*pts[0]))
    for pt in pts[1:]:
        path.lineTo(QPointF(*pt))
    if close:
        path.closeSubpath()
    p.drawPath(path)
    return path


@_icon("gauge")
def _gauge(p, col):
    p.drawArc(QRectF(3, 4, 18, 18), 210 * 16, -240 * 16)
    p.drawLine(QPointF(12, 13), QPointF(16.4, 8.6))
    p.setBrush(col)
    p.drawEllipse(QPointF(12, 13), 1.5, 1.5)




@_icon("battery")
def _battery(p, col):
    p.drawRoundedRect(QRectF(2.5, 7, 16.5, 10), 2.2, 2.2)
    p.drawLine(QPointF(21.3, 10.5), QPointF(21.3, 13.5))
    p.setBrush(col)
    p.drawRoundedRect(QRectF(5, 9.5, 7, 5), 1, 1)






@_icon("pulse")
def _pulse(p, col):
    _poly(p, [(2, 12.5), (6.5, 12.5), (9, 6), (13, 19), (15.5, 10), (17, 12.5), (22, 12.5)])


@_icon("bolt")
def _bolt(p, col):
    path = _poly(p, [(13.2, 2.5), (5.5, 13.5), (11, 13.5), (10, 21.5), (18.5, 9.5), (13, 9.5)], True)
    return path










@_icon("check")
def _check(p, col):
    _poly(p, [(5, 12.5), (10, 17.5), (19, 7)])


@_icon("plus")
def _plus(p, col):
    p.drawLine(QPointF(12, 5), QPointF(12, 19))
    p.drawLine(QPointF(5, 12), QPointF(19, 12))


@_icon("minus")
def _minus(p, col):
    p.drawLine(QPointF(5, 12), QPointF(19, 12))


@_icon("chevron_down")
def _chev_d(p, col):
    _poly(p, [(6, 9.5), (12, 15.5), (18, 9.5)])


@_icon("chevron_right")
def _chev_r(p, col):
    _poly(p, [(9.5, 6), (15.5, 12), (9.5, 18)])


@_icon("close")
def _close(p, col):
    p.drawLine(QPointF(6, 6), QPointF(18, 18))
    p.drawLine(QPointF(18, 6), QPointF(6, 18))


@_icon("lock")
def _lock(p, col):
    p.drawRoundedRect(QRectF(5.5, 11, 13, 9), 2, 2)
    p.drawArc(QRectF(8, 4, 8, 10), 0, 180 * 16)
    p.drawPoint(QPointF(12, 15.5))




@_icon("plug")
def _plug(p, col):
    p.drawLine(QPointF(9, 3), QPointF(9, 8))
    p.drawLine(QPointF(15, 3), QPointF(15, 8))
    p.drawRoundedRect(QRectF(6, 8, 12, 6), 2, 2)
    p.drawArc(QRectF(8, 9, 8, 9), 180 * 16, 180 * 16)
    p.drawLine(QPointF(12, 18), QPointF(12, 21))


@_icon("mouse")
def _mouse(p, col):
    p.drawRoundedRect(QRectF(6.5, 2.5, 11, 19), 5.5, 5.5)
    p.drawLine(QPointF(12, 2.8), QPointF(12, 9.5))
    p.drawLine(QPointF(6.6, 9.5), QPointF(17.4, 9.5))
    p.drawLine(QPointF(12, 4.6), QPointF(12, 7.4))


@_icon("layers")
def _layers(p, col):
    _poly(p, [(12, 3.5), (21, 8.5), (12, 13.5), (3, 8.5)], close=True)
    _poly(p, [(3, 12.5), (12, 17.5), (21, 12.5)])
    _poly(p, [(3, 16.5), (12, 21.5), (21, 16.5)])


@_icon("info")
def _info(p, col):
    p.drawEllipse(QPointF(12, 12), 9, 9)
    p.drawLine(QPointF(12, 11), QPointF(12, 16.5))
    p.drawPoint(QPointF(12, 7.8))


@_icon("save")
def _save(p, col):
    p.drawRoundedRect(QRectF(4, 4, 16, 16), 2, 2)
    p.drawRect(QRectF(8, 4, 8, 5))
    p.drawRect(QRectF(7.5, 13, 9, 7))


@_icon("refresh")
def _refresh(p, col):
    p.drawArc(QRectF(4.5, 4.5, 15, 15), 30 * 16, 280 * 16)
    _poly(p, [(16.5, 2.8), (19.2, 6.4), (14.8, 7.6)])


def draw_icon(p: QPainter, name: str, rect: QRectF, color, width: float = 1.7, fill=None):
    """Stroke icon `name` into `rect` (square-fit, centred). `fill` optionally
    fills closed shapes (bolt) with a translucent colour."""
    fn = _ICONS.get(name)
    if fn is None:
        return
    col = QColor(color)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    side = min(rect.width(), rect.height())
    s = side / 24.0
    p.translate(rect.center().x() - side / 2.0, rect.center().y() - side / 2.0)
    p.scale(s, s)
    pen = QPen(col, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(QColor(fill) if fill is not None else Qt.BrushStyle.NoBrush)
    fn(p, col)
    p.restore()


def has_icon(name: str) -> bool:
    return name in _ICONS
