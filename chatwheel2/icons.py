"""Векторные иконки колеса (рисуются QPainter в системе координат 24x24)."""
from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)

ICON_ALIASES: dict[str, str] = {
    "copy": "copy",
    "paste": "paste",
    "clipboard": "paste",
    "cut": "cut",
    "scissors": "cut",
    "undo": "undo",
    "redo": "redo",
    "enter": "enter",
    "return": "enter",
    "key": "key",
    "password": "key",
    "select_all": "select_all",
    "select-all": "select_all",
    "select": "select_all",
    "text": "text",
    "type": "text",
    "bolt": "bolt",
    "hotkey": "bolt",
    "flash": "bolt",
    "terminal": "terminal",
    "command": "terminal",
    "cmd": "terminal",
    "dot": "dot",
    "sparkle": "dot",
    "default": "dot",
}

ICON_NAMES = (
    "copy",
    "paste",
    "cut",
    "undo",
    "redo",
    "enter",
    "key",
    "select_all",
    "text",
    "bolt",
    "terminal",
    "dot",
)


def resolve_icon(name: str | None) -> str:
    if not name:
        return "dot"
    return ICON_ALIASES.get(name.strip().lower(), "dot")


def _rounded_rect_path(x: float, y: float, w: float, h: float, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, w, h), r, r)
    return path


def _draw_copy(p: QPainter, color: QColor, fill: QColor | None) -> None:
    p.drawPath(_rounded_rect_path(9.0, 9.0, 11.5, 11.5, 2.2))
    back = QPainterPath(QPointF(6.2, 15.2))
    back.lineTo(5.2, 15.2)
    back.arcTo(QRectF(3.0, 3.0, 4.4, 4.4), 180, -90)
    back.lineTo(3.0, 5.2)
    back.arcTo(QRectF(3.0, 3.0, 4.4, 4.4), 90, 90)
    back.lineTo(12.8, 3.0)
    back.arcTo(QRectF(12.8, 3.0, 4.4, 4.4), 180, -90)
    back.lineTo(15.2, 6.2)
    p.drawPath(back)


def _draw_paste(p: QPainter, color: QColor, fill: QColor | None) -> None:
    p.drawPath(_rounded_rect_path(5.0, 4.6, 14.0, 16.0, 2.4))
    clip = _rounded_rect_path(8.8, 2.2, 6.4, 4.4, 1.6)
    if fill is not None:
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(fill))
        p.drawPath(clip)
        p.restore()
    p.drawPath(clip)
    p.drawLine(QPointF(8.6, 11.8), QPointF(15.4, 11.8))
    p.drawLine(QPointF(8.6, 15.8), QPointF(13.6, 15.8))


def _draw_cut(p: QPainter, color: QColor, fill: QColor | None) -> None:
    p.drawEllipse(QPointF(6.0, 6.0), 2.9, 2.9)
    p.drawEllipse(QPointF(6.0, 18.0), 2.9, 2.9)
    p.drawLine(QPointF(20.0, 4.0), QPointF(8.1, 15.9))
    p.drawLine(QPointF(14.5, 14.5), QPointF(20.0, 20.0))
    p.drawLine(QPointF(8.1, 8.1), QPointF(12.0, 12.0))


def _draw_undo(p: QPainter, color: QColor, fill: QColor | None) -> None:
    p.drawPolyline(
        [
            QPointF(9.0, 14.0),
            QPointF(4.0, 9.0),
            QPointF(9.0, 4.0),
        ]
    )
    path = QPainterPath(QPointF(4.0, 9.0))
    path.lineTo(14.5, 9.0)
    path.arcTo(QRectF(9.0, 9.0, 11.0, 11.0), 90.0, -180.0)
    path.lineTo(11.0, 20.0)
    p.drawPath(path)


def _draw_redo(p: QPainter, color: QColor, fill: QColor | None) -> None:
    p.save()
    p.translate(24.0, 0.0)
    p.scale(-1.0, 1.0)
    _draw_undo(p, color, fill)
    p.restore()


def _draw_enter(p: QPainter, color: QColor, fill: QColor | None) -> None:
    p.drawPolyline(
        [
            QPointF(9.0, 10.0),
            QPointF(4.0, 15.0),
            QPointF(9.0, 20.0),
        ]
    )
    path = QPainterPath(QPointF(20.0, 4.0))
    path.lineTo(20.0, 11.0)
    path.arcTo(QRectF(12.0, 11.0, 8.0, 8.0), 0.0, -90.0)
    path.lineTo(4.0, 15.0)
    p.drawPath(path)


def _draw_key(p: QPainter, color: QColor, fill: QColor | None) -> None:
    p.drawEllipse(QPointF(7.8, 16.2), 4.3, 4.3)
    p.drawLine(QPointF(10.9, 13.1), QPointF(20.0, 4.0))
    p.drawLine(QPointF(17.2, 6.8), QPointF(19.8, 9.4))
    p.drawLine(QPointF(14.6, 9.4), QPointF(16.8, 11.6))


def _draw_select_all(p: QPainter, color: QColor, fill: QColor | None) -> None:
    pen = QPen(color, 1.9)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pen.setDashPattern([1.6, 1.3])
    p.save()
    p.setPen(pen)
    p.drawPath(_rounded_rect_path(3.4, 3.4, 17.2, 17.2, 2.6))
    p.restore()
    p.drawPath(_rounded_rect_path(8.0, 8.0, 8.0, 8.0, 1.6))


def _draw_text(p: QPainter, color: QColor, fill: QColor | None) -> None:
    p.save()
    font = QFont(p.font())
    font.setPixelSize(17)
    font.setBold(True)
    p.setFont(font)
    p.setPen(QPen(color))
    p.drawText(QRectF(0.0, 0.0, 24.0, 24.0), int(Qt.AlignmentFlag.AlignCenter), "Aa")
    p.restore()


def _draw_bolt(p: QPainter, color: QColor, fill: QColor | None) -> None:
    path = QPainterPath(QPointF(13.2, 1.8))
    for pt in [(3.8, 13.6), (11.0, 13.6), (10.4, 22.2), (20.2, 10.2), (13.0, 10.2)]:
        path.lineTo(*pt)
    path.closeSubpath()
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(color))
    p.drawPath(path)
    p.restore()


def _draw_terminal(p: QPainter, color: QColor, fill: QColor | None) -> None:
    p.drawPath(_rounded_rect_path(3.0, 4.4, 18.0, 15.2, 2.4))
    p.drawPolyline(
        [
            QPointF(7.0, 9.4),
            QPointF(10.6, 12.5),
            QPointF(7.0, 15.6),
        ]
    )
    p.drawLine(QPointF(13.0, 15.6), QPointF(17.0, 15.6))


def _draw_dot(p: QPainter, color: QColor, fill: QColor | None) -> None:
    path = QPainterPath(QPointF(12.0, 2.0))
    path.cubicTo(12.8, 8.0, 16.0, 11.2, 22.0, 12.0)
    path.cubicTo(16.0, 12.8, 12.8, 16.0, 12.0, 22.0)
    path.cubicTo(11.2, 16.0, 8.0, 12.8, 2.0, 12.0)
    path.cubicTo(8.0, 11.2, 11.2, 8.0, 12.0, 2.0)
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(color))
    p.drawPath(path)
    p.restore()


_DRAWERS = {
    "copy": _draw_copy,
    "paste": _draw_paste,
    "cut": _draw_cut,
    "undo": _draw_undo,
    "redo": _draw_redo,
    "enter": _draw_enter,
    "key": _draw_key,
    "select_all": _draw_select_all,
    "text": _draw_text,
    "bolt": _draw_bolt,
    "terminal": _draw_terminal,
    "dot": _draw_dot,
}


def draw_icon(
    painter: QPainter,
    name: str,
    rect: QRectF,
    color: QColor,
    fill: QColor | None = None,
) -> None:
    """Нарисовать иконку ``name`` в прямоугольнике ``rect``."""
    canonical = resolve_icon(name)
    painter.save()
    painter.translate(rect.left(), rect.top())
    painter.scale(rect.width() / 24.0, rect.height() / 24.0)
    pen = QPen(color, 1.9)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    _DRAWERS[canonical](painter, color, fill)
    painter.restore()


def make_app_icon(size: int = 64) -> QIcon:
    """Иконка приложения/трея: мини-колесо с градиентным кольцом."""
    icon = QIcon()
    for mult in (1, 2):
        px = size * mult
        pm = QPixmap(px, px)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        c = px / 2.0
        outer = px * 0.46
        inner = px * 0.21
        grad = QLinearGradient(0, 0, px, px)
        grad.setColorAt(0.0, QColor("#5b8cff"))
        grad.setColorAt(1.0, QColor("#8b5cf6"))
        ring = QPainterPath()
        ring.addEllipse(QPointF(c, c), outer, outer)
        hole = QPainterPath()
        hole.addEllipse(QPointF(c, c), inner, inner)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawPath(ring.subtracted(hole))
        # насечки-секторы
        p.setPen(QPen(QColor(15, 18, 30, 200), max(1.0, px * 0.022)))
        for i in range(8):
            a = math.radians(i * 45.0 + 22.5)
            p.drawLine(
                QPointF(c + inner * math.cos(a), c + inner * math.sin(a)),
                QPointF(c + outer * math.cos(a), c + outer * math.sin(a)),
            )
        hub = QRadialGradient(c, c - px * 0.05, inner)
        hub.setColorAt(0.0, QColor("#20263b"))
        hub.setColorAt(1.0, QColor("#0e1220"))
        p.setPen(QPen(QColor(255, 255, 255, 45), max(1.0, px * 0.015)))
        p.setBrush(QBrush(hub))
        p.drawEllipse(QPointF(c, c), inner * 0.96, inner * 0.96)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff"))
        r = px * 0.055
        p.drawEllipse(QPointF(c, c), r, r)
        p.end()
        icon.addPixmap(pm)
    return icon
