"""Приложение ChatWheel2: контроллер колеса, трей и горячая перезагрузка конфига."""
from __future__ import annotations

import logging
import os
import platform
import sys
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from PyQt6.QtCore import (
    QFileSystemWatcher,
    QObject,
    QTimer,
    QUrl,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import QDesktopServices, QGuiApplication
from PyQt6.QtWidgets import (
    QApplication,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
)

from . import APP_NAME, __version__
from .actions import ActionError, ActionExecutor
from .backends import (
    NullInjector,
    create_injector,
    create_trigger_listener,
    diagnose_trigger,
)
from .config import ActionSpec, Config, ConfigError, load_config
from .icons import make_app_icon
from .wheel import OverlayMode, WheelOverlay

log = logging.getLogger("chatwheel2")


# ---------------------------------------------------------------------------
# Диагностика
# ---------------------------------------------------------------------------
def diagnostics_lines(
    config: Config,
    config_path: Path,
    injector,
    notes: list[str],
    extra_lines: list[str] | None = None,
) -> tuple[list[str], bool]:
    """Собрать текстовый отчёт о готовности приложения."""
    lines: list[str] = [f"{APP_NAME} {__version__}", f"ОС: {platform.platform()}"]
    if sys.platform.startswith("linux"):
        lines.append(
            "Сессия: "
            f"XDG_SESSION_TYPE={os.environ.get('XDG_SESSION_TYPE', '')!r}, "
            f"WAYLAND_DISPLAY={os.environ.get('WAYLAND_DISPLAY', '')!r}, "
            f"DISPLAY={os.environ.get('DISPLAY', '')!r}"
        )
    if extra_lines:
        lines.extend(extra_lines)
    lines.append(f"Конфиг: {config_path} (действий: {len(config.actions)})")
    lines.append(
        "Действия: "
        + ", ".join(f"{a.label} [{a.type}]" for a in config.actions)
    )
    lines.append(f"Триггер: {config.trigger_label} ({config.trigger})")
    lines.append(f"Ввод: {injector.name}")
    for note in notes:
        lines.append(f"  примечание: {note}")
    if isinstance(injector, NullInjector):
        lines.append(f"  ошибка: {injector.reason}")
    trig_lines, trig_ok = diagnose_trigger(config.trigger)
    lines.append("Проверка триггера:")
    lines.extend("  " + line for line in trig_lines)
    for warning in config.warnings:
        lines.append(f"Предупреждение: {warning}")
    ok = bool(trig_ok) and not isinstance(injector, NullInjector)
    lines.append("Итог: " + ("всё готово к работе" if ok else "есть проблемы — см. выше"))
    return lines, ok


# ---------------------------------------------------------------------------
# Контроллер колеса
# ---------------------------------------------------------------------------
class WheelController(QObject):
    """Связывает триггер, оверлей колеса и инжектор ввода."""

    error = pyqtSignal(str)
    info = pyqtSignal(str)
    config_applied = pyqtSignal()

    def __init__(
        self,
        config: Config,
        config_path: str | os.PathLike[str],
        overlay: WheelOverlay,
        *,
        injector=None,
        executor: ActionExecutor | None = None,
        listener_factory=None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.config = config
        self.config_path = Path(config_path)
        self.overlay = overlay
        self.injector_notes: list[str] = []
        if injector is None:
            injector, notes = create_injector()
            self.injector_notes = list(notes)
        self.injector = injector
        self.executor = executor or ActionExecutor(injector)
        self._listener_factory = listener_factory or create_trigger_listener

        self._wheel_actions: list[ActionSpec] = []
        self._trigger_down = False
        self._pending_action: ActionSpec | None = None
        self._closed = False
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="chatwheel2-action")

        self.overlay.finished.connect(self._on_wheel_finished)
        self.overlay.set_actions(config.actions)
        self.overlay.set_appearance(config.appearance)
        self._listener = self._make_listener(config.trigger)

    # -- жизненный цикл --------------------------------------------------
    def _make_listener(self, trigger: str):
        listener = self._listener_factory(trigger)
        listener.activated.connect(self._on_trigger_pressed)
        listener.deactivated.connect(self._on_trigger_released)
        if hasattr(listener, "warning"):
            listener.warning.connect(self._on_listener_warning)
        return listener

    def start(self) -> None:
        self._listener.start()

    def stop(self) -> None:
        if self._closed:
            return
        self._pending_action = None
        if self.overlay.isVisible():
            self.overlay.cancel()
        self._closed = True
        try:
            self._listener.stop()
        except Exception as exc:  # pragma: no cover
            log.debug("listener.stop: %s", exc)
        try:
            self._pool.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        try:
            self.injector.close()
        except Exception as exc:  # pragma: no cover
            log.debug("injector.close: %s", exc)

    # -- триггер ---------------------------------------------------------
    @pyqtSlot()
    def _on_trigger_pressed(self) -> None:
        if self._closed:
            return
        if self.overlay.isVisible():
            self._trigger_down = True
            return
        self._trigger_down = True
        self._pending_action = None
        self._open_wheel()

    @pyqtSlot()
    def _on_trigger_released(self) -> None:
        if self._closed:
            return
        self._trigger_down = False
        if self.overlay.isVisible():
            self.overlay.confirm()
            return
        self._flush_pending()

    def show_wheel(self) -> None:
        """Открыть колесо вручную (пункт трея, --show)."""
        if self._closed or self.overlay.isVisible():
            return
        self._pending_action = None
        self._open_wheel()

    def _open_wheel(self) -> None:
        self._wheel_actions = list(self.config.actions)
        self.overlay.set_actions(self._wheel_actions)
        self.overlay.set_appearance(self.config.appearance)
        self.overlay.open_wheel()

    # -- выбор действия --------------------------------------------------
    @pyqtSlot(int)
    def _on_wheel_finished(self, index: int) -> None:
        if self._closed:
            return
        if index is None or index < 0 or index >= len(self._wheel_actions):
            self._pending_action = None
            return
        action = self._wheel_actions[index]
        if self._trigger_down:
            # Клик выбрал действие, но триггер ещё зажат (например, Right Ctrl):
            # ждём отпускания, чтобы не залип модификатор при вводе.
            self._pending_action = action
        else:
            self._pending_action = None
            self._schedule_action(action)

    def _flush_pending(self) -> None:
        action = self._pending_action
        self._pending_action = None
        if action is not None:
            self._schedule_action(action)

    def _schedule_action(self, action: ActionSpec) -> None:
        delay = max(0, int(self.config.execute_delay_ms))
        log.debug("Выполняю «%s» через %d мс", action.label, delay)
        QTimer.singleShot(delay, lambda a=action: self._launch_action(a))

    def _launch_action(self, action: ActionSpec) -> None:
        if self._closed:
            return
        try:
            future = self._pool.submit(self._execute_guarded, action)
        except RuntimeError:
            return
        future.add_done_callback(self._on_action_done)

    def _execute_guarded(self, action: ActionSpec) -> str | None:
        try:
            self.executor.execute(action)
            return None
        except ActionError as exc:
            return str(exc)
        except Exception as exc:  # pragma: no cover
            return f"Действие «{action.label}» не выполнено: {exc}"

    def _on_action_done(self, future: Future) -> None:
        try:
            err = future.result()
        except Exception as exc:  # pragma: no cover
            err = str(exc)
        if err:
            self.error.emit(err)

    # -- конфигурация ----------------------------------------------------
    def reload_config(self, *, silent: bool = False) -> bool:
        try:
            cfg, _path = load_config(self.config_path)
        except ConfigError as exc:
            self.error.emit(f"Ошибка конфигурации: {exc}")
            return False
        old_trigger = self.config.trigger
        if self.overlay.isVisible():
            self.overlay.cancel()
        self._pending_action = None
        self.config = cfg
        self.overlay.set_actions(cfg.actions)
        self.overlay.set_appearance(cfg.appearance)
        if cfg.trigger != old_trigger:
            try:
                self._listener.stop()
            except Exception:
                pass
            try:
                self._listener = self._make_listener(cfg.trigger)
                self._listener.start()
            except Exception as exc:
                self.error.emit(f"Не удалось применить триггер {cfg.trigger!r}: {exc}")
        self.config_applied.emit()
        for warning in cfg.warnings:
            self.info.emit(warning)
        if not silent:
            self.info.emit("Конфигурация перезагружена")
        return True

    @pyqtSlot(str)
    def _on_listener_warning(self, text: str) -> None:
        self.error.emit(text)


# ---------------------------------------------------------------------------
# Среда выполнения: трей, наблюдение за конфигом, уведомления
# ---------------------------------------------------------------------------
class ChatWheelRuntime(QObject):
    def __init__(
        self,
        app: QApplication,
        config_path: str | os.PathLike[str] | None = None,
        *,
        show_on_start: bool = False,
    ):
        super().__init__()
        self.app = app
        try:
            config, path = load_config(config_path)
        except ConfigError:
            raise
        self.config = config
        self.config_path = path
        self._last_error = ""
        self._shutdown_done = False

        platform_name = QGuiApplication.platformName()
        mode = OverlayMode.WAYLAND if platform_name == "wayland" else OverlayMode.WINDOW
        self.platform_name = platform_name
        self.overlay_mode = mode

        self.overlay = WheelOverlay(config.actions, config.appearance, mode)
        self.controller = WheelController(config, path, self.overlay)
        self.controller.error.connect(self._notify_error)
        self.controller.info.connect(self._notify_info)
        self.controller.config_applied.connect(self._on_config_applied)

        self._tray: QSystemTrayIcon | None = None
        self._tray_menu: QMenu | None = None
        self._header_action = None
        self._setup_tray()

        self._watcher = QFileSystemWatcher(self)
        self._watch_timer = QTimer(self)
        self._watch_timer.setSingleShot(True)
        self._watch_timer.setInterval(450)
        self._watch_timer.timeout.connect(self._on_config_file_changed)
        self._watcher.fileChanged.connect(self._on_watch_signal)
        self._watcher.directoryChanged.connect(self._on_watch_signal)
        self._watch_config()

        self.controller.start()
        self.app.aboutToQuit.connect(self.shutdown)

        notes = list(self.controller.injector_notes)
        for note in notes:
            log.warning("%s", note)
        if notes or isinstance(self.controller.injector, NullInjector):
            QTimer.singleShot(700, self._notify_startup)
        if show_on_start:
            QTimer.singleShot(450, self.controller.show_wheel)

    # -- трей ------------------------------------------------------------
    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.warning("Системный трей недоступен — меню трея отключено")
            return
        tray = QSystemTrayIcon(make_app_icon(), self)
        menu = QMenu()
        self._header_action = menu.addAction("")
        self._header_action.setEnabled(False)
        menu.addSeparator()
        action = menu.addAction("Открыть колесо")
        action.triggered.connect(self.controller.show_wheel)
        action = menu.addAction("Открыть config.json")
        action.triggered.connect(self._open_config)
        action = menu.addAction("Перезагрузить конфиг")
        action.triggered.connect(self._reload_manual)
        action = menu.addAction("Проверка окружения")
        action.triggered.connect(self._show_diagnostics)
        menu.addSeparator()
        action = menu.addAction("Выход")
        action.triggered.connect(self._quit)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        self._tray = tray
        self._tray_menu = menu
        self._update_tray_texts()
        tray.show()

    def _update_tray_texts(self) -> None:
        trigger = self.controller.config.trigger_label
        if self._tray is not None:
            self._tray.setToolTip(f"{APP_NAME} — триггер: {trigger} (удерживайте)")
        if self._header_action is not None:
            self._header_action.setText(f"Триггер колеса: {trigger} (удерживайте)")

    @pyqtSlot()
    def _on_config_applied(self) -> None:
        self.config = self.controller.config
        self._update_tray_texts()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.controller.show_wheel()

    def _open_config(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.config_path)))

    def _reload_manual(self) -> None:
        if self.controller.reload_config(silent=False):
            self._last_error = ""
        self._watch_config()

    def _show_diagnostics(self) -> None:
        QMessageBox.information(
            None,
            f"{APP_NAME} — проверка окружения",
            self._diagnostics_text(),
        )

    def _diagnostics_text(self) -> str:
        mode_text = (
            "полноэкранный оверлей (Wayland)"
            if self.overlay_mode == OverlayMode.WAYLAND
            else "окно у курсора (X11/Windows)"
        )
        extra = [f"Qt-платформа: {self.platform_name}", f"Режим колеса: {mode_text}"]
        lines, _ok = diagnostics_lines(
            self.controller.config,
            self.config_path,
            self.controller.injector,
            self.controller.injector_notes,
            extra_lines=extra,
        )
        if self._last_error:
            lines.append(f"Последняя ошибка: {self._last_error}")
        return "\n".join(lines)

    # -- уведомления -----------------------------------------------------
    def _show_tray_message(
        self, text: str, icon: QSystemTrayIcon.MessageIcon, msec: int
    ) -> None:
        if self._tray is not None and self._tray.isVisible():
            self._tray.showMessage(APP_NAME, text, icon, msec)

    @pyqtSlot(str)
    def _notify_error(self, text: str) -> None:
        log.error("%s", text)
        if text == self._last_error:
            return
        self._last_error = text
        self._show_tray_message(text, QSystemTrayIcon.MessageIcon.Warning, 6000)

    @pyqtSlot(str)
    def _notify_info(self, text: str) -> None:
        log.info("%s", text)
        self._show_tray_message(text, QSystemTrayIcon.MessageIcon.Information, 2500)

    def _notify_startup(self) -> None:
        injector = self.controller.injector
        if isinstance(injector, NullInjector):
            self._notify_error(injector.reason)
            return
        notes = self.controller.injector_notes
        if notes:
            log.warning("%s", notes[-1])
            # Не считаем это ошибкой конфига: показываем предупреждение один раз.
            self._show_tray_message(notes[-1], QSystemTrayIcon.MessageIcon.Warning, 6000)

    # -- наблюдение за конфигом -------------------------------------------
    def _watch_config(self) -> None:
        for path in list(self._watcher.files()):
            self._watcher.removePath(path)
        for path in list(self._watcher.directories()):
            self._watcher.removePath(path)
        if self.config_path.exists():
            self._watcher.addPath(str(self.config_path))
        if self.config_path.parent.exists():
            self._watcher.addPath(str(self.config_path.parent))

    @pyqtSlot(str)
    def _on_watch_signal(self, _path: str) -> None:
        self._watch_timer.start()

    def _on_config_file_changed(self) -> None:
        if not self.config_path.exists():
            self._watch_config()
            return
        ok = self.controller.reload_config(silent=True)
        if ok:
            self._last_error = ""
            self.config = self.controller.config
            self._notify_info("Конфигурация перезагружена")
        self._watch_config()

    # -- завершение --------------------------------------------------------
    def _quit(self) -> None:
        self.app.quit()

    def shutdown(self) -> None:
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._watch_timer.stop()
        self.controller.stop()
        if self._tray is not None:
            self._tray.hide()
