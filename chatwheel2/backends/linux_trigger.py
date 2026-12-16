"""Linux: глобальный триггер колеса через evdev (/dev/input/event*).

Чтение устройств ввода не требует root, если пользователь имеет доступ
к /dev/input/event* (группа input или ACL от systemd-logind / udev).
"""
from __future__ import annotations

import glob
import os
import selectors
import threading
import time

from PyQt6.QtCore import QObject, pyqtSignal

from ..keys import linux_code, pretty_name

EV_KEY = 1


class TriggerState:
    """Чистая логика: превращает поток событий EV_KEY в press/release.

    Поддерживает несколько устройств (дубли событий от разных узлов):
    нажатие фиксируется по первому устройству, отпускание — по последнему.
    """

    def __init__(self, code: int):
        self.code = code
        self._down_devices: set[object] = set()
        self._down = False

    @property
    def is_down(self) -> bool:
        return self._down

    def feed(self, device_id: object, ev_type: int, code: int, value: int) -> str | None:
        if ev_type != EV_KEY or code != self.code:
            return None
        if value == 2:  # autorepeat
            return None
        if value == 1:
            self._down_devices.add(device_id)
            if not self._down:
                self._down = True
                return "press"
            return None
        if value == 0:
            self._down_devices.discard(device_id)
            if self._down and not self._down_devices:
                self._down = False
                return "release"
        return None

    def forget_device(self, device_id: object) -> str | None:
        if device_id not in self._down_devices:
            return None
        self._down_devices.discard(device_id)
        if self._down and not self._down_devices:
            self._down = False
            return "release"
        return None

    def reset(self) -> None:
        self._down_devices.clear()
        self._down = False


def _is_virtual_device(name: str) -> bool:
    lowered = name.lower()
    return "ydotool" in lowered or "chatwheel2" in lowered


def scan_trigger_devices(trigger: str) -> tuple[list[tuple[str, str]], list[str], int]:
    """Найти читаемые устройства, умеющие триггер.

    Возвращает: (подходящие [(path, name)], ошибки доступа, код клавиши).
    """
    import evdev

    code = linux_code(trigger)
    matches: list[tuple[str, str]] = []
    errors: list[str] = []
    for path in sorted(glob.glob("/dev/input/event*")):
        try:
            dev = evdev.InputDevice(path)
        except OSError as exc:
            errors.append(f"{path}: {exc.strerror or exc}")
            continue
        try:
            caps = dev.capabilities().get(evdev.ecodes.EV_KEY, [])
            if code in caps and not _is_virtual_device(dev.name):
                matches.append((path, dev.name))
        finally:
            dev.close()
    return matches, errors, code


class EvdevTriggerListener(QObject):
    """Слушает /dev/input/event* в фоновом потоке и шлёт activated/deactivated."""

    activated = pyqtSignal()
    deactivated = pyqtSignal()
    warning = pyqtSignal(str)

    def __init__(self, trigger: str, *, parent: QObject | None = None):
        super().__init__(parent)
        self._trigger = trigger
        self._code = linux_code(trigger)
        self._state = TriggerState(self._code)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def trigger(self) -> str:
        return self._trigger

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._state.reset()
        self._thread = threading.Thread(
            target=self._run, name="chatwheel2-evdev", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.5)
        self._thread = None

    # ------------------------------------------------------------------
    def _run(self) -> None:
        import evdev

        selector = selectors.DefaultSelector()
        devices: dict[str, object] = {}
        registered: set[str] = set()
        last_scan = 0.0
        started = time.monotonic()
        warned_no_devices = False
        try:
            while not self._stop.is_set():
                now = time.monotonic()
                if now - last_scan >= 1.2:
                    last_scan = now
                    self._drop_removed(selector, devices, registered)
                    for path in sorted(glob.glob("/dev/input/event*")):
                        if path in devices:
                            continue
                        try:
                            dev = evdev.InputDevice(path)
                        except OSError:
                            continue
                        try:
                            caps = dev.capabilities().get(evdev.ecodes.EV_KEY, [])
                        except OSError:
                            try:
                                dev.close()
                            except OSError:
                                pass
                            continue
                        if self._code not in caps or _is_virtual_device(dev.name):
                            try:
                                dev.close()
                            except OSError:
                                pass
                            continue
                        try:
                            selector.register(dev.fileno(), selectors.EVENT_READ, data=path)
                        except (OSError, ValueError):
                            try:
                                dev.close()
                            except OSError:
                                pass
                            continue
                        devices[path] = dev
                        registered.add(path)

                    if devices:
                        warned_no_devices = False
                    elif not warned_no_devices and time.monotonic() - started > 1.5:
                        warned_no_devices = True
                        self.warning.emit(
                            "Не найдено доступных устройств ввода для клавиши "
                            f"{pretty_name(self._trigger)}. Проверьте права на /dev/input "
                            "(группа input или udev-правило, см. README)."
                        )

                if not devices:
                    self._stop.wait(0.25)
                    continue

                try:
                    ready = selector.select(timeout=0.25)
                except OSError:
                    ready = []
                for key, _mask in ready:
                    path = key.data
                    dev = devices.get(path)
                    if dev is None:
                        continue
                    try:
                        events = list(dev.read())  # type: ignore[attr-defined]
                    except BlockingIOError:
                        continue
                    except OSError:
                        self._drop_device(selector, devices, registered, path)
                        continue
                    for ev in events:
                        signal_name = self._state.feed(path, ev.type, ev.code, ev.value)
                        if signal_name == "press":
                            self.activated.emit()
                        elif signal_name == "release":
                            self.deactivated.emit()
        finally:
            for path in list(devices):
                self._drop_device(selector, devices, registered, path)
            selector.close()

    def _drop_removed(self, selector, devices: dict[str, object], registered: set[str]) -> None:
        for path in list(devices):
            if not os.path.exists(path):
                self._drop_device(selector, devices, registered, path)

    def _drop_device(
        self,
        selector,
        devices: dict[str, object],
        registered: set[str],
        path: str,
    ) -> None:
        dev = devices.pop(path, None)
        if path in registered:
            registered.discard(path)
            try:
                selector.unregister(dev.fileno())  # type: ignore[union-attr]
            except Exception:
                pass
        if dev is not None:
            try:
                dev.close()  # type: ignore[attr-defined]
            except Exception:
                pass
        signal_name = self._state.forget_device(path)
        if signal_name == "release":
            self.deactivated.emit()
