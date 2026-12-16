import math
import unittest

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, QSize, Qt
from PyQt6.QtGui import (
    QColor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QWheelEvent,
)
from PyQt6.QtWidgets import QApplication

from chatwheel2.config import ActionSpec, Appearance, default_config
from chatwheel2.icons import ICON_ALIASES, ICON_NAMES, draw_icon, make_app_icon, resolve_icon
from chatwheel2.wheel import (
    OverlayMode,
    WheelMetrics,
    WheelOverlay,
    cycle_selection,
    sector_for_point,
)

_app = QApplication.instance() or QApplication([])


def mouse_move(ov: WheelOverlay, x: float, y: float) -> None:
    local = QPointF(x, y)
    glob = QPointF(ov.mapToGlobal(QPoint(int(x), int(y))))
    ev = QMouseEvent(
        QEvent.Type.MouseMove,
        local,
        glob,
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    ov.mouseMoveEvent(ev)


def mouse_press(ov: WheelOverlay, button: Qt.MouseButton, x: float = 0, y: float = 0) -> None:
    local = QPointF(x, y)
    glob = QPointF(ov.mapToGlobal(QPoint(int(x), int(y))))
    ev = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        local,
        glob,
        button,
        button,
        Qt.KeyboardModifier.NoModifier,
    )
    ov.mousePressEvent(ev)


def mouse_wheel(ov: WheelOverlay, delta_y: int) -> None:
    ev = QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(0, 0),
        QPoint(0, delta_y),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    ov.wheelEvent(ev)


def key_press(ov: WheelOverlay, key: Qt.Key) -> None:
    ov.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))


class PureGeometryTests(unittest.TestCase):
    def test_sector_for_point_eight(self):
        # Сектор 0 сверху, далее по часовой стрелке.
        self.assertEqual(sector_for_point(0, -100, 8, 30), 0)
        self.assertEqual(sector_for_point(100, -100, 8, 30), 1)
        self.assertEqual(sector_for_point(100, 0, 8, 30), 2)
        self.assertEqual(sector_for_point(100, 100, 8, 30), 3)
        self.assertEqual(sector_for_point(0, 100, 8, 30), 4)
        self.assertEqual(sector_for_point(-100, 100, 8, 30), 5)
        self.assertEqual(sector_for_point(-100, 0, 8, 30), 6)
        self.assertEqual(sector_for_point(-100, -100, 8, 30), 7)

    def test_boundary_angles(self):
        # Граница между секторами 0 и 1 — угол -67.5° для 8 секторов.
        r = 100
        a = math.radians(-67.5 + 1.0)
        self.assertEqual(sector_for_point(r * math.cos(a), r * math.sin(a), 8, 30), 1)
        a = math.radians(-67.5 - 1.0)
        self.assertEqual(sector_for_point(r * math.cos(a), r * math.sin(a), 8, 30), 0)

    def test_deadzone_and_empty(self):
        self.assertIsNone(sector_for_point(0, 0, 8, 30))
        self.assertIsNone(sector_for_point(20, 20, 8, 30))  # расстояние 28.3 < 30
        self.assertEqual(sector_for_point(30, 0, 8, 30), 2)
        self.assertIsNone(sector_for_point(100, 0, 0, 30))
        self.assertIsNone(sector_for_point(100, 0, -1, 30))

    def test_cycle_selection(self):
        self.assertEqual(cycle_selection(None, 1, 8), 0)
        self.assertEqual(cycle_selection(None, -1, 8), 7)
        self.assertEqual(cycle_selection(0, -1, 8), 7)
        self.assertEqual(cycle_selection(7, 1, 8), 0)
        self.assertEqual(cycle_selection(3, 1, 8), 4)
        self.assertIsNone(cycle_selection(0, 1, 0))

    def test_metrics_scale(self):
        m1 = WheelMetrics.for_scale(1.0)
        m2 = WheelMetrics.for_scale(1.5)
        self.assertAlmostEqual(m2.outer, m1.outer * 1.5)
        self.assertAlmostEqual(m2.inner, m1.inner * 1.5)
        self.assertAlmostEqual(m2.deadzone, m1.deadzone * 1.5)
        self.assertGreater(m1.deadzone, 0)
        self.assertGreater(m1.outer, m1.label_radius)
        self.assertGreater(m1.label_radius, m1.icon_radius)
        self.assertGreater(m1.icon_radius, m1.inner)
        self.assertLess(m1.hub_radius, m1.inner)


class WheelInteractionTests(unittest.TestCase):
    def setUp(self):
        self.cfg = default_config()
        self.ov = WheelOverlay(self.cfg.actions, self.cfg.appearance, OverlayMode.WINDOW)
        self.events = []
        self.ov.finished.connect(self.events.append)

    def tearDown(self):
        self.ov.hide()
        self.ov.deleteLater()

    def test_open_resets_and_release_without_selection_does_nothing(self):
        self.ov.open_wheel()
        self.assertTrue(self.ov.isVisible())
        self.assertIsNone(self.ov.selection)
        self.ov.confirm()
        self.assertEqual(self.events, [-1])
        self.assertFalse(self.ov.isVisible())

    def test_center_is_window_center(self):
        self.ov.open_wheel()
        c = self.ov._center
        self.assertAlmostEqual(c.x(), self.ov.width() / 2.0, delta=0.6)
        self.assertAlmostEqual(c.y(), self.ov.height() / 2.0, delta=0.6)

    def _select_relative(self, dx, dy):
        c = self.ov._center
        mouse_move(self.ov, c.x() + dx, c.y() + dy)

    def test_move_selects_sector_and_confirm_returns_index(self):
        self.ov.open_wheel()
        self._select_relative(100, -100)  # вправо-вверх → сектор 1
        self.assertEqual(self.ov.selection, 1)
        self.ov.confirm()
        self.assertEqual(self.events, [1])

    def test_moving_back_to_deadzone_clears_selection(self):
        self.ov.open_wheel()
        self._select_relative(100, 0)
        self.assertEqual(self.ov.selection, 2)
        self._select_relative(2, 2)
        self.assertIsNone(self.ov.selection)
        self.ov.confirm()
        self.assertEqual(self.events, [-1])

    def test_click_left_executes_right_click_cancels(self):
        self.ov.open_wheel()
        self._select_relative(0, 100)  # сектор 4
        self.assertEqual(self.ov.selection, 4)
        mouse_press(self.ov, Qt.MouseButton.LeftButton)
        self.assertEqual(self.events, [4])

        self.events.clear()
        self.ov.open_wheel()
        self._select_relative(0, 100)
        mouse_press(self.ov, Qt.MouseButton.RightButton)
        self.assertEqual(self.events, [-1])

    def test_click_in_deadzone_cancels(self):
        self.ov.open_wheel()
        mouse_press(self.ov, Qt.MouseButton.LeftButton)
        self.assertEqual(self.events, [-1])

    def test_escape_cancels(self):
        self.ov.open_wheel()
        self._select_relative(0, -100)
        key_press(self.ov, Qt.Key.Key_Escape)
        self.assertEqual(self.events, [-1])

    def test_other_key_does_not_cancel(self):
        self.ov.open_wheel()
        key_press(self.ov, Qt.Key.Key_A)
        self.assertTrue(self.ov.isVisible())
        self.assertEqual(self.events, [])

    def test_scroll_cycles_and_release_uses_manual_selection(self):
        self.ov.open_wheel()
        mouse_wheel(self.ov, -120)  # вниз → сектор 0
        self.assertEqual(self.ov.selection, 0)
        mouse_wheel(self.ov, -120)  # → 1
        self.assertEqual(self.ov.selection, 1)
        mouse_wheel(self.ov, 120)  # вверх → 0
        self.assertEqual(self.ov.selection, 0)
        mouse_wheel(self.ov, 120)  # вверх → 7
        self.assertEqual(self.ov.selection, 7)
        # лёгкое дрожание мыши не сбрасывает ручной выбор
        self._select_relative(2, 1)
        self.assertEqual(self.ov.selection, 7)
        # заметное движение возвращает выбор по направлению
        self._select_relative(100, 0)
        self.assertEqual(self.ov.selection, 2)
        self.ov.confirm()
        self.assertEqual(self.events, [2])

    def test_scroll_up_from_none_selects_last(self):
        self.ov.open_wheel()
        mouse_wheel(self.ov, 120)
        self.assertEqual(self.ov.selection, len(self.cfg.actions) - 1)

    def test_confirm_only_once(self):
        self.ov.open_wheel()
        self._select_relative(0, -100)
        self.ov.confirm()
        self.ov.confirm()
        self.ov.cancel()
        self.assertEqual(self.events, [0])

    def test_close_event_cancels(self):
        self.ov.open_wheel()
        self._select_relative(0, -100)
        self.ov.close()
        self.assertFalse(self.ov.isVisible())
        self.assertEqual(self.events, [-1])

    def test_reopen_resets_selection(self):
        self.ov.open_wheel()
        self._select_relative(0, -100)
        self.assertEqual(self.ov.selection, 0)
        self.ov.cancel()
        self.events.clear()
        self.ov.open_wheel()
        self.assertIsNone(self.ov.selection)
        self.ov.cancel()
        self.assertEqual(self.events, [-1])

    def test_set_actions_and_appearance(self):
        self.ov.open_wheel()
        self.ov.cancel()
        new_actions = [ActionSpec("a", "A", "dot", "text", text="a"), ActionSpec("b", "B", "dot", "text", text="b")]
        self.ov.set_actions(new_actions)
        self.ov.set_appearance(Appearance(scale=0.8, dim=0))
        self.assertEqual(self.ov.width(), int(math.ceil(2 * (220 * 0.8 + 34 * 0.8))))
        self.events.clear()
        self.ov.open_wheel()
        self._select_relative(0, 100)  # при 2 секторах низ — сектор 1
        self.assertEqual(self.ov.selection, 1)
        self.ov.confirm()
        self.assertEqual(self.events, [1])

    def test_empty_actions_do_not_open(self):
        ov = WheelOverlay([], Appearance(), OverlayMode.WINDOW)
        results = []
        ov.finished.connect(results.append)
        ov.open_wheel()
        self.assertFalse(ov.isVisible())
        self.assertEqual(results, [])
        ov.deleteLater()


class WheelPaintingTests(unittest.TestCase):
    def test_render_all_default_sectors(self):
        cfg = default_config()
        ov = WheelOverlay(cfg.actions, cfg.appearance, OverlayMode.WINDOW)
        ov.open_wheel()
        ov._appear = 1.0  # без ожидания анимации появления
        n = len(cfg.actions)
        for i in range(n):
            angle = math.radians(-90.0 + i * 360.0 / n)
            dx, dy = 120 * math.cos(angle), 120 * math.sin(angle)
            mouse_move(ov, ov._center.x() + dx, ov._center.y() + dy)
            self.assertEqual(ov.selection, i)
            img = QImage(ov.size(), QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(QColor(0, 0, 0, 0))
            ov.render(img)
            # В центре колеса и в области кольца есть непрозрачные пиксели.
            center = img.pixelColor(ov.width() // 2, ov.height() // 2)
            self.assertGreater(center.alpha(), 200)
            opaque = sum(
                1
                for y in range(0, img.height(), 8)
                for x in range(0, img.width(), 8)
                if img.pixelColor(x, y).alpha() > 0
            )
            self.assertGreater(opaque, 200)
        ov.cancel()
        ov.deleteLater()

    def test_wayland_fullscreen_paint_has_backdrop(self):
        cfg = default_config()
        ov = WheelOverlay(cfg.actions, cfg.appearance, OverlayMode.WAYLAND)
        ov._virtual_geometry = QRect(0, 0, 700, 700)
        ov.setGeometry(0, 0, 700, 700)
        ov._center = QPointF(350, 350)
        ov._pointer = QPointF(350, 250)
        ov._appear = 1.0
        ov._selection = 0
        img = QImage(700, 700, QImage.Format.Format_ARGB32_Premultiplied)
        base = QColor(200, 210, 220)
        img.fill(base)
        p = QPainter(img)
        ov.render(p)
        p.end()
        corner = img.pixelColor(5, 5)
        # затемнение фона применилось
        self.assertLess(corner.red(), base.red())
        self.assertEqual(corner.alpha(), 255)
        ov.deleteLater()

    def test_all_icons_drawn(self):
        for alias, canonical in ICON_ALIASES.items():
            self.assertIn(canonical, ICON_NAMES, alias)
        for name in ICON_NAMES:
            img = QImage(64, 64, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(QColor(0, 0, 0, 0))
            p = QPainter(img)
            draw_icon(p, name, img.rect().toRectF(), QColor("white"), QColor("#141826"))
            p.end()
            filled = sum(
                1 for y in range(64) for x in range(64) if img.pixelColor(x, y).alpha() > 0
            )
            self.assertGreater(filled, 10, name)
        self.assertEqual(resolve_icon("unknown-icon"), "dot")
        self.assertEqual(resolve_icon(None), "dot")

    def test_app_icon_not_null(self):
        icon = make_app_icon(32)
        self.assertFalse(icon.isNull())
        self.assertFalse(icon.pixmap(32, 32).isNull())


if __name__ == "__main__":
    unittest.main()
