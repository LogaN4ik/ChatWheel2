"""Радиальное колесо действий (оверлей) в стиле Dota 2 / Battlefield."""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

from PyQt6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QEnterEvent,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QWheelEvent,
)
from PyQt6.QtWidgets import QWidget

from .config import ActionSpec, Appearance
from .icons import draw_icon


class OverlayMode(str, Enum):
    """Режим показа колеса.

    WAYLAND — полноэкранный оверлей (на Wayland нельзя двигать окно
    произвольно); после закрытия фокус возвращается в приложение.
    WINDOW — небольшое окно по центру курсора (X11, Windows).
    """

    WAYLAND = "wayland"
    WINDOW = "window"


@dataclass(frozen=True)
class WheelMetrics:
    outer: float
    inner: float
    hub_radius: float
    deadzone: float
    icon_radius: float
    label_radius: float
    icon_size: float
    center_icon: float
    label_font_px: float
    center_font_px: float
    hint_font_px: float
    margin: float

    @classmethod
    def for_scale(cls, scale: float) -> "WheelMetrics":
        s = float(scale)
        outer = 220.0 * s
        inner = 84.0 * s
        return cls(
            outer=outer,
            inner=inner,
            hub_radius=inner - 6.0 * s,
            deadzone=max(30.0 * s, inner * 0.36),
            icon_radius=inner + (outer - inner) * 0.42,
            label_radius=inner + (outer - inner) * 0.745,
            icon_size=30.0 * s,
            center_icon=30.0 * s,
            label_font_px=13.0 * s,
            center_font_px=13.5 * s,
            hint_font_px=12.0 * s,
            margin=34.0 * s,
        )


def sector_for_point(dx: float, dy: float, count: int, deadzone: float) -> int | None:
    """Определить номер сектора по вектору от центра колеса к курсору.

    Сектор 0 расположен сверху (угол -90°), нумерация — по часовой стрелке.
    Внутри мёртвой зоны возвращается None.
    """
    if count <= 0:
        return None
    if math.hypot(dx, dy) < deadzone:
        return None
    step = 360.0 / count
    angle = math.degrees(math.atan2(dy, dx))
    rel = (angle + 90.0 + step / 2.0) % 360.0
    return int(rel // step) % count


def cycle_selection(current: int | None, direction: int, count: int) -> int | None:
    """Следующий/предыдущий сектор при прокрутке колеса мыши."""
    if count <= 0:
        return None
    if current is None:
        return 0 if direction >= 0 else count - 1
    return (current + (1 if direction >= 0 else -1)) % count


class WheelOverlay(QWidget):
    """Полупрозрачное радиальное меню.

    Сигнал ``finished(index)`` испускается один раз после закрытия:
    index >= 0 — выбранное действие, index == -1 — отмена/пустой выбор.
    """

    finished = pyqtSignal(int)

    def __init__(
        self,
        actions: list[ActionSpec],
        appearance: Appearance | None = None,
        mode: OverlayMode = OverlayMode.WINDOW,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._mode = mode
        self._appearance = appearance or Appearance()
        self._scale = float(self._appearance.scale)
        self._dim = int(self._appearance.dim)
        self._metrics = WheelMetrics.for_scale(self._scale)
        self._actions: list[ActionSpec] = list(actions)

        self._center: QPointF | None = None
        self._pointer: QPointF | None = None
        self._selection: int | None = None
        self._manual = False
        self._manual_pointer: QPointF | None = None
        self._appear = 1.0
        self._virtual_geometry = QRect()
        self._finished_pending = False

        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        if mode == OverlayMode.WAYLAND:
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        else:
            flags |= Qt.WindowType.WindowDoesNotAcceptFocus
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setMouseTracking(True)
        self.setWindowTitle("ChatWheel2")

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(120)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._on_anim_value)

        self._fallback_timer = QTimer(self)
        self._fallback_timer.setSingleShot(True)
        self._fallback_timer.timeout.connect(self._resolve_center_fallback)

        if mode == OverlayMode.WINDOW:
            sz = self._window_size()
            self.resize(sz, sz)

    # ------------------------------------------------------------------
    # Настройка
    # ------------------------------------------------------------------
    def set_actions(self, actions: list[ActionSpec]) -> None:
        self._actions = list(actions)
        if self._mode == OverlayMode.WINDOW:
            sz = self._window_size()
            self.resize(sz, sz)
        self.update()

    def set_appearance(self, appearance: Appearance) -> None:
        self._appearance = appearance
        self._scale = float(appearance.scale)
        self._dim = int(appearance.dim)
        self._metrics = WheelMetrics.for_scale(self._scale)
        if self._mode == OverlayMode.WINDOW:
            sz = self._window_size()
            self.resize(sz, sz)
        self.update()

    @property
    def selection(self) -> int | None:
        return self._selection

    @property
    def mode(self) -> OverlayMode:
        return self._mode

    def _window_size(self) -> int:
        m = self._metrics
        return int(math.ceil(2.0 * (m.outer + m.margin)))

    # ------------------------------------------------------------------
    # Открытие / закрытие
    # ------------------------------------------------------------------
    def open_wheel(self) -> None:
        if not self._actions:
            return
        self._selection = None
        self._manual = False
        self._manual_pointer = None
        self._finished_pending = False
        self._appear = 0.0

        if self._mode == OverlayMode.WAYLAND:
            virtual = QRect()
            for screen in QGuiApplication.screens():
                virtual = virtual.united(screen.geometry())
            if virtual.isEmpty():
                geo = QGuiApplication.primaryScreen().geometry()
                virtual = geo
            self._virtual_geometry = virtual
            self._center = None
            self._pointer = None
            self.setGeometry(virtual)
            self.show()
            self.raise_()
            self.activateWindow()
            self._fallback_timer.start(140)
        else:
            size = self._window_size()
            self.resize(size, size)
            window_size = QSize(size, size)
            cursor = QCursor.pos()
            top_left = QPoint(cursor.x() - size // 2, cursor.y() - size // 2)
            self.setGeometry(QRect(top_left, window_size))
            self._center = QPointF(size / 2.0, size / 2.0)
            self._pointer = QPointF(self._center)
            self.show()
            self.raise_()

        self._anim.stop()
        self._anim.start()
        self.update()

    def confirm(self) -> None:
        """Подтвердить текущий выбор (например, при отпускании триггера)."""
        if not self.isVisible() or self._finished_pending:
            return
        idx = self._selection if self._selection is not None else -1
        self._finish(idx)

    def cancel(self) -> None:
        if not self.isVisible() or self._finished_pending:
            return
        self._finish(-1)

    def _finish(self, index: int) -> None:
        self._finished_pending = True
        self._anim.stop()
        self._fallback_timer.stop()
        self.hide()
        self._center = None
        self._pointer = None
        self._finished_pending = False
        self.finished.emit(index)

    # ------------------------------------------------------------------
    # Анимация
    # ------------------------------------------------------------------
    def _on_anim_value(self, value: object) -> None:
        try:
            self._appear = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            self._appear = 1.0
        self.update()

    # ------------------------------------------------------------------
    # Позиционирование
    # ------------------------------------------------------------------
    def _clamp_center(self, local_pos: QPointF) -> QPointF:
        """Центр колеса = позиция курсора, но с отступом от краёв экрана."""
        overlay_tl = self.geometry().topLeft()
        gpos = QPoint(
            int(round(local_pos.x())) + overlay_tl.x(),
            int(round(local_pos.y())) + overlay_tl.y(),
        )
        screen = QGuiApplication.screenAt(gpos) or QGuiApplication.primaryScreen()
        if screen is None:
            return QPointF(local_pos)
        sg = screen.geometry()
        m = self._metrics.outer + 14.0 * self._scale
        left, right = sg.left() + m, sg.left() + sg.width() - m
        gx = min(max(float(gpos.x()), left), right) if left <= right else float(sg.center().x())
        top, bottom = sg.top() + m, sg.top() + sg.height() - m
        if top <= bottom:
            gy = min(max(float(gpos.y()), top), bottom)
        else:
            gy = float(sg.center().y())
        return QPointF(gx - overlay_tl.x(), gy - overlay_tl.y())

    def _set_initial_pointer(self, local_pos: QPointF) -> None:
        self._center = self._clamp_center(local_pos)
        self._pointer = QPointF(local_pos)
        self._selection = None
        self._fallback_timer.stop()
        self.update()

    def _resolve_center_fallback(self) -> None:
        if not self.isVisible() or self._center is not None:
            return
        overlay_tl = self.geometry().topLeft()
        gpos = QCursor.pos()
        local = QPointF(gpos.x() - overlay_tl.x(), gpos.y() - overlay_tl.y())
        self._set_initial_pointer(local)

    # ------------------------------------------------------------------
    # Выбор сектора
    # ------------------------------------------------------------------
    def _update_selection_from_pointer(self) -> None:
        if self._center is None or self._pointer is None:
            return
        dx = self._pointer.x() - self._center.x()
        dy = self._pointer.y() - self._center.y()
        idx = sector_for_point(dx, dy, len(self._actions), self._metrics.deadzone)
        if idx != self._selection:
            self._selection = idx
            self.update()

    # ------------------------------------------------------------------
    # События ввода
    # ------------------------------------------------------------------
    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802 (Qt API)
        if self._mode == OverlayMode.WAYLAND and self._center is None:
            try:
                self._set_initial_pointer(event.position())
            except Exception:
                pass
        super().enterEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position()
        if self._mode == OverlayMode.WAYLAND and self._center is None:
            self._set_initial_pointer(pos)
            return
        self._pointer = QPointF(pos)
        if self._manual:
            if self._manual_pointer is not None:
                moved = (pos - self._manual_pointer).manhattanLength()
                if moved > 10.0 * self._scale:
                    self._manual = False
                else:
                    return
            else:
                self._manual = False
        self._update_selection_from_pointer()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta == 0:
            return
        n = len(self._actions)
        direction = -1 if delta > 0 else 1
        self._selection = cycle_selection(self._selection, direction, n)
        self._manual = True
        self._manual_pointer = QPointF(self._pointer) if self._pointer is not None else None
        self.update()
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.cancel()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        button = event.button()
        if button == Qt.MouseButton.LeftButton:
            if self._selection is None:
                self.cancel()
            else:
                self.confirm()
            event.accept()
            return
        if button == Qt.MouseButton.RightButton:
            self.cancel()
            event.accept()
            return
        super().mousePressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        event.ignore()
        if self.isVisible():
            self.cancel()

    # ------------------------------------------------------------------
    # Отрисовка
    # ------------------------------------------------------------------
    def _font(self, px: float, weight: QFont.Weight = QFont.Weight.DemiBold) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(max(8, int(round(px))))
        font.setWeight(weight)
        return font

    @staticmethod
    def _sector_path(a0: float, a1: float, outer: float, inner: float) -> QPainterPath:
        """Кольцевой сектор между углами a0 и a1 (в градусах, по часовой от +X)."""
        ro_rect = QRectF(-outer, -outer, 2.0 * outer, 2.0 * outer)
        ri_rect = QRectF(-inner, -inner, 2.0 * inner, 2.0 * inner)
        a0r = math.radians(a0)
        a1r = math.radians(a1)
        path = QPainterPath(QPointF(outer * math.cos(a0r), outer * math.sin(a0r)))
        # В Qt углы отсчитываются против часовой стрелки от +X (ось Y вверх),
        # поэтому знак угла меняем.
        path.arcTo(ro_rect, -a0, -(a1 - a0))
        path.lineTo(inner * math.cos(a1r), inner * math.sin(a1r))
        path.arcTo(ri_rect, -a1, (a1 - a0))
        path.closeSubpath()
        return path

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._center is None or not self._actions:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        appear = max(0.0, min(1.0, self._appear))
        m = self._metrics
        s = self._scale
        n = len(self._actions)
        step = 360.0 / n
        gap = min(1.8, step * 0.08) if n > 1 else 0.0

        if self._mode == OverlayMode.WAYLAND and self._dim > 0:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(6, 8, 14, int(self._dim * appear)))
            p.drawRect(self.rect())

        scale = 0.90 + 0.10 * appear
        p.save()
        p.translate(self._center.x(), self._center.y())
        p.scale(scale, scale)

        # Мягкая тень под колесом.
        p.setPen(Qt.PenStyle.NoPen)
        for extra, alpha, dy in ((16.0 * s, 18, 12.0 * s), (8.0 * s, 30, 7.0 * s), (2.0 * s, 52, 4.0 * s)):
            p.setBrush(QColor(0, 0, 0, int(alpha * appear)))
            p.drawEllipse(QPointF(0.0, dy), m.outer + extra, m.outer + extra)

        # Сектора.
        for i, action in enumerate(self._actions):
            selected = i == self._selection
            a0 = -90.0 - step / 2.0 + i * step + gap / 2.0
            a1 = -90.0 - step / 2.0 + (i + 1) * step - gap / 2.0
            ro = m.outer + (4.0 * s if selected else 0.0)
            ri = m.inner - (1.5 * s if selected else 0.0)
            path = self._sector_path(a0, a1, ro, ri)

            if selected:
                mid = math.radians(-90.0 + i * step)
                grad = QLinearGradient(
                    QPointF(ri * math.cos(mid), ri * math.sin(mid)),
                    QPointF(ro * math.cos(mid), ro * math.sin(mid)),
                )
                grad.setColorAt(0.0, QColor("#4f7dff"))
                grad.setColorAt(1.0, QColor("#8b5cf6"))
                p.setBrush(QBrush(grad))
                p.setPen(QPen(QColor(255, 255, 255, 95), 1.4 * s))
            else:
                p.setBrush(QColor(20, 24, 38, int(232 * appear)))
                p.setPen(QPen(QColor(255, 255, 255, 26), 1.0 * s))
            p.drawPath(path)

            mid = math.radians(-90.0 + i * step)
            # Иконка.
            icon_center = QPointF(m.icon_radius * math.cos(mid), m.icon_radius * math.sin(mid))
            icon_size = m.icon_size * (1.08 if selected else 1.0)
            icon_color = QColor(255, 255, 255) if selected else QColor(212, 220, 238)
            draw_icon(
                p,
                action.icon,
                QRectF(
                    icon_center.x() - icon_size / 2.0,
                    icon_center.y() - icon_size / 2.0,
                    icon_size,
                    icon_size,
                ),
                icon_color,
            )

            # Подпись.
            label_center = QPointF(m.label_radius * math.cos(mid), m.label_radius * math.sin(mid))
            chord = max(24.0 * s, 2.0 * m.label_radius * math.sin(math.radians(step / 2.0)) - 10.0 * s)
            font = self._font(m.label_font_px)
            fm = QFontMetricsF(font)
            text = fm.elidedText(action.label, Qt.TextElideMode.ElideRight, chord)
            p.setFont(font)
            p.setPen(QColor(255, 255, 255) if selected else QColor(198, 208, 230, 235))
            p.drawText(
                QRectF(label_center.x() - chord / 2.0, label_center.y() - 10.0 * s, chord, 20.0 * s),
                int(Qt.AlignmentFlag.AlignCenter),
                text,
            )

        # Центральная втулка.
        hub_grad = QRadialGradient(QPointF(0.0, -m.hub_radius * 0.3), m.hub_radius * 1.4)
        hub_grad.setColorAt(0.0, QColor(26, 32, 52, int(246 * appear)))
        hub_grad.setColorAt(1.0, QColor(9, 12, 22, int(246 * appear)))
        p.setBrush(QBrush(hub_grad))
        p.setPen(QPen(QColor(255, 255, 255, 42), 1.4 * s))
        p.drawEllipse(QPointF(0.0, 0.0), m.hub_radius, m.hub_radius)

        if self._selection is not None and 0 <= self._selection < n:
            action = self._actions[self._selection]
            icon_size = m.center_icon
            draw_icon(
                p,
                action.icon,
                QRectF(-icon_size / 2.0, -icon_size / 2.0 - 13.0 * s, icon_size, icon_size),
                QColor(255, 255, 255),
            )
            font = self._font(m.center_font_px)
            fm = QFontMetricsF(font)
            max_w = m.hub_radius * 1.55
            text = fm.elidedText(action.label, Qt.TextElideMode.ElideRight, max_w)
            p.setFont(font)
            p.setPen(QColor(255, 255, 255))
            p.drawText(
                QRectF(-max_w / 2.0, 7.0 * s, max_w, 22.0 * s),
                int(Qt.AlignmentFlag.AlignCenter),
                text,
            )
        else:
            icon_size = 20.0 * s
            draw_icon(
                p,
                "dot",
                QRectF(-icon_size / 2.0, -14.0 * s - icon_size / 2.0, icon_size, icon_size),
                QColor(150, 164, 200, 220),
            )
            font = self._font(m.hint_font_px, QFont.Weight.Medium)
            p.setFont(font)
            p.setPen(QColor(162, 176, 208, 232))
            p.drawText(
                QRectF(-m.hub_radius, 4.0 * s, 2.0 * m.hub_radius, 20.0 * s),
                int(Qt.AlignmentFlag.AlignCenter),
                "Выберите",
            )
            p.drawText(
                QRectF(-m.hub_radius, 21.0 * s, 2.0 * m.hub_radius, 20.0 * s),
                int(Qt.AlignmentFlag.AlignCenter),
                "действие",
            )

        p.restore()
        p.end()
