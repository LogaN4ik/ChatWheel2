import json
import tempfile
import time
import unittest
from pathlib import Path

from PyQt6.QtCore import QCoreApplication, QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication

from chatwheel2.app import WheelController
from chatwheel2.config import Config, default_config

_app = QApplication.instance() or QApplication([])


def wait_until(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.005)
    QCoreApplication.processEvents()
    return predicate()


def settle(ms=60):
    deadline = time.monotonic() + ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.005)


class FakeOverlay(QObject):
    finished = pyqtSignal(int)

    def __init__(self):
        super().__init__()
        self.visible = False
        self.actions = []
        self.appearance = None
        self.selection = None
        self.opened = 0

    def set_actions(self, actions):
        self.actions = list(actions)

    def set_appearance(self, appearance):
        self.appearance = appearance

    def open_wheel(self):
        self.visible = True
        self.selection = None
        self.opened += 1

    def isVisible(self):  # noqa: N802
        return self.visible

    def confirm(self):
        if not self.visible:
            return
        self._finish(self.selection if self.selection is not None else -1)

    def cancel(self):
        if not self.visible:
            return
        self._finish(-1)

    def _finish(self, index):
        self.visible = False
        self.finished.emit(index)

    # помощники для тестов
    def click_sector(self, index):
        self.selection = index
        self.confirm()


class FakeListener(QObject):
    activated = pyqtSignal()
    deactivated = pyqtSignal()
    warning = pyqtSignal(str)

    def __init__(self, trigger):
        super().__init__()
        self.trigger = trigger
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def press(self):
        self.activated.emit()

    def release(self):
        self.deactivated.emit()


class FakeInjector:
    name = "fake"

    def __init__(self):
        self.calls = []
        self.closed = False

    def type_text(self, text, *, sensitive=False):
        self.calls.append(("type", text, sensitive))

    def send_hotkey(self, tokens):
        self.calls.append(("hotkey", tuple(tokens)))

    def close(self):
        self.closed = True


def make_config(actions=None, trigger="rightctrl", delay=0):
    data = default_config().to_dict()
    data["execute_delay_ms"] = delay
    data["trigger"] = trigger
    if actions is not None:
        data["actions"] = actions
    return Config.from_dict(data)


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "config.json"
        self.config = make_config()
        self.config.save(self.path)
        self.overlay = FakeOverlay()
        self.injector = FakeInjector()
        self.listeners = []
        self.controller = WheelController(
            self.config,
            self.path,
            self.overlay,
            injector=self.injector,
            listener_factory=self._make_listener,
        )
        self.errors = []
        self.infos = []
        self.applied = 0
        self.controller.error.connect(self.errors.append)
        self.controller.info.connect(self.infos.append)
        self.controller.config_applied.connect(self._on_applied)
        self.controller.start()
        self.listener = self.listeners[0]

    def _on_applied(self):
        self.applied += 1

    def _make_listener(self, trigger):
        listener = FakeListener(trigger)
        self.listeners.append(listener)
        return listener

    def tearDown(self):
        self.controller.stop()
        self.overlay.deleteLater()
        for listener in self.listeners:
            listener.deleteLater()
        self.tmp.cleanup()

    # ------------------------------------------------------------------
    def test_press_opens_wheel_release_executes_selection(self):
        self.listener.press()
        self.assertTrue(self.overlay.visible)
        self.assertEqual(self.overlay.opened, 1)
        self.overlay.selection = 0  # Копировать
        self.listener.release()
        self.assertFalse(self.overlay.visible)
        self.assertTrue(wait_until(lambda: ("hotkey", ("ctrl", "c")) in self.injector.calls))
        self.assertEqual(len(self.injector.calls), 1)
        self.assertEqual(self.errors, [])

    def test_release_without_selection_does_nothing(self):
        self.listener.press()
        self.listener.release()
        self.assertFalse(self.overlay.visible)
        settle(80)
        self.assertEqual(self.injector.calls, [])

    def test_cancel_does_nothing_on_release(self):
        self.listener.press()
        self.overlay.cancel()
        self.listener.release()
        settle(80)
        self.assertEqual(self.injector.calls, [])

    def test_click_while_trigger_held_waits_for_release(self):
        self.listener.press()
        self.overlay.click_sector(1)  # Вставить, но Right Ctrl ещё зажат
        self.assertFalse(self.overlay.visible)
        settle(90)
        self.assertEqual(self.injector.calls, [])
        self.listener.release()
        self.assertTrue(wait_until(lambda: ("hotkey", ("ctrl", "v")) in self.injector.calls))
        self.assertEqual(len(self.injector.calls), 1)

    def test_cancelled_overlay_with_trigger_still_held_then_release(self):
        self.listener.press()
        self.overlay.click_sector(2)
        self.overlay.cancel()  # уже скрыто — ничего не делает
        self.listener.release()
        self.assertTrue(wait_until(lambda: len(self.injector.calls) == 1))

    def test_manual_show_then_click_executes(self):
        self.controller.show_wheel()
        self.assertTrue(self.overlay.visible)
        self.overlay.click_sector(3)
        self.assertTrue(wait_until(lambda: ("hotkey", ("ctrl", "z")) in self.injector.calls))

    def test_manual_show_then_trigger_press_and_click_waits_for_release(self):
        self.controller.show_wheel()
        self.listener.press()  # колесо уже открыто — не переоткрываем
        self.assertEqual(self.overlay.opened, 1)
        self.overlay.click_sector(4)
        settle(80)
        self.assertEqual(self.injector.calls, [])
        self.listener.release()
        self.assertTrue(wait_until(lambda: ("hotkey", ("ctrl", "y")) in self.injector.calls))

    def test_password_action_passes_sensitive_flag(self):
        self.listener.press()
        self.overlay.click_sector(6)  # Пароль (пустой в конфиге по умолчанию)
        self.listener.release()
        self.assertTrue(wait_until(lambda: len(self.errors) == 1))
        self.assertIn("пароль не задан", self.errors[0].lower())
        self.assertEqual(self.injector.calls, [])

    def test_password_value_typed_sensitive(self):
        cfg = make_config(
            actions=[{"id": "p", "label": "Пароль", "type": "password", "value": "p@ss"}]
        )
        cfg.save(self.path)
        self.assertTrue(self.controller.reload_config(silent=True))
        self.listener.press()
        self.overlay.click_sector(0)
        self.listener.release()
        self.assertTrue(wait_until(lambda: ("type", "p@ss", True) in self.injector.calls))

    def test_action_delay_is_respected(self):
        cfg = make_config(delay=120)
        cfg.save(self.path)
        self.assertTrue(self.controller.reload_config(silent=True))
        self.listener.press()
        self.overlay.click_sector(0)
        self.listener.release()
        settle(50)
        self.assertEqual(self.injector.calls, [])
        self.assertTrue(wait_until(lambda: len(self.injector.calls) == 1, timeout=1.5))

    def test_trigger_while_wheel_visible_sets_trigger_down(self):
        self.controller.show_wheel()
        self.listener.press()
        self.overlay.click_sector(0)
        settle(80)
        self.assertEqual(self.injector.calls, [])
        self.listener.release()
        self.assertTrue(wait_until(lambda: len(self.injector.calls) == 1))

    def test_command_action(self):
        commands = []
        self.controller.executor.command_runner = commands.append
        cfg = make_config(actions=[{"id": "c", "label": "Команда", "type": "command", "command": "notify-send hi"}])
        cfg.save(self.path)
        self.assertTrue(self.controller.reload_config(silent=True))
        self.listener.press()
        self.overlay.click_sector(0)
        self.listener.release()
        self.assertTrue(wait_until(lambda: commands == ["notify-send hi"]))

    def test_reload_config_updates_actions_and_restarts_listener_on_trigger_change(self):
        data = json.loads(self.path.read_text(encoding="utf-8"))
        data["trigger"] = "mouse_side"
        data["actions"] = [{"id": "t", "label": "Текст", "type": "text", "text": "привет"}]
        data["execute_delay_ms"] = 0
        self.path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        self.assertTrue(self.controller.reload_config())
        self.assertEqual(self.applied, 1)
        self.assertIn("Конфигурация перезагружена", self.infos)
        self.assertEqual([a.id for a in self.overlay.actions], ["t"])
        self.assertEqual(self.controller.config.trigger, "mouse_side")
        self.assertEqual(len(self.listeners), 2)
        self.assertTrue(self.listeners[0].stopped)
        self.assertEqual(self.listeners[1].trigger, "mouse_side")
        self.assertTrue(self.listeners[1].started)

        self.listener = self.listeners[1]
        self.listener.press()
        self.overlay.click_sector(0)
        self.listener.release()
        self.assertTrue(wait_until(lambda: ("type", "привет", False) in self.injector.calls))

    def test_reload_invalid_config_keeps_old_config_and_reports_error(self):
        self.path.write_text("{ broken", encoding="utf-8")
        self.assertFalse(self.controller.reload_config())
        self.assertEqual(self.controller.config.trigger, "rightctrl")
        self.assertEqual(len(self.controller.config.actions), 8)
        self.assertEqual(len(self.errors), 1)
        self.assertIn("Ошибка конфигурации", self.errors[0])
        self.assertEqual(self.applied, 0)

    def test_reload_while_wheel_open_cancels_pending(self):
        self.listener.press()
        self.overlay.click_sector(0)  # pending, триггер зажат
        self.assertTrue(self.controller.reload_config(silent=True))
        self.listener.release()
        settle(80)
        self.assertEqual(self.injector.calls, [])

    def test_pending_click_cancelled_by_reload(self):
        self.listener.press()
        self.overlay.click_sector(0)  # pending
        cfg = make_config()
        cfg.save(self.path)
        self.assertTrue(self.controller.reload_config(silent=True))
        self.listener.release()
        settle(80)
        self.assertEqual(self.injector.calls, [])

    def test_stop_closes_injector_and_listener(self):
        self.listener.press()
        self.controller.stop()
        self.assertTrue(self.injector.closed)
        self.assertTrue(self.listener.stopped)
        self.assertFalse(self.overlay.visible)


class RuntimeSmokeTest(unittest.TestCase):
    def test_runtime_starts_and_shuts_down_with_offscreen(self):
        from chatwheel2.app import ChatWheelRuntime

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            # На время теста подменяем бэкенды, чтобы не трогать реальные устройства.
            import chatwheel2.app as app_module

            old_injector = app_module.create_injector
            old_listener = app_module.create_trigger_listener
            old_tray_cls = app_module.QSystemTrayIcon
            created = []

            class FakeTrayIcon:
                @staticmethod
                def isSystemTrayAvailable():
                    return False

            app_module.QSystemTrayIcon = FakeTrayIcon

            def fake_injector():
                return FakeInjector(), ["тестовое примечание"]

            def fake_listener(trigger):
                lst = FakeListener(trigger)
                created.append(lst)
                return lst

            app_module.create_injector = fake_injector
            app_module.create_trigger_listener = fake_listener
            try:
                runtime = ChatWheelRuntime(_app, config_path=path)
                _app.processEvents()
                self.assertTrue(path.exists())
                self.assertEqual(runtime.overlay_mode.value, "window")
                self.assertEqual(len(created), 1)
                self.assertTrue(created[0].started)
                self.assertIsNone(runtime._tray)
                runtime.shutdown()
            finally:
                app_module.create_injector = old_injector
                app_module.create_trigger_listener = old_listener
                app_module.QSystemTrayIcon = old_tray_cls
                for lst in created:
                    lst.deleteLater()
                runtime.overlay.deleteLater()
                runtime.deleteLater()


if __name__ == "__main__":
    unittest.main()
