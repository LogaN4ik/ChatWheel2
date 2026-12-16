"""Выбор платформенного бэкенда (Linux / Windows)."""
from __future__ import annotations

import sys

from ..keys import is_mouse_token, pretty_name, windows_vk
from .base import Injector, InjectorError, NullInjector

__all__ = [
    "Injector",
    "InjectorError",
    "NullInjector",
    "create_injector",
    "create_trigger_listener",
    "diagnose_trigger",
]


def create_injector() -> tuple[Injector, list[str]]:
    """Создать лучший доступный инжектор ввода. Возвращает (инжектор, примечания)."""
    if sys.platform == "win32":
        from .windows_input import SendInputInjector

        try:
            return SendInputInjector(), []
        except InjectorError as exc:
            return NullInjector(str(exc)), [str(exc)]
    if sys.platform.startswith("linux"):
        from .linux_input import create_linux_injector

        return create_linux_injector()
    reason = "ChatWheel2 поддерживает только Linux и Windows"
    return NullInjector(reason), [reason]


def create_trigger_listener(trigger: str):
    """Создать слушатель глобального триггера (QObject с activated/deactivated)."""
    if sys.platform == "win32":
        from .windows_trigger import WindowsTriggerListener

        return WindowsTriggerListener(trigger)
    if sys.platform.startswith("linux"):
        from .linux_trigger import EvdevTriggerListener

        return EvdevTriggerListener(trigger)
    raise RuntimeError("ChatWheel2 поддерживает только Linux и Windows")


def diagnose_trigger(trigger: str) -> tuple[list[str], bool]:
    """Проверить, сможет ли приложение поймать триггер. Возвращает (строки, ok)."""
    if sys.platform == "win32":
        from .windows_trigger import describe_trigger

        return [f"Триггер: {describe_trigger(trigger)}"], True
    if sys.platform.startswith("linux"):
        from .linux_trigger import scan_trigger_devices

        matches, errors, code = scan_trigger_devices(trigger)
        lines = [f"Триггер: {pretty_name(trigger)} (evdev-код {code})"]
        if matches:
            lines.append("Устройства ввода:")
            for path, name in matches:
                lines.append(f"  - {path}: {name}")
            return lines, True
        lines.append("Подходящих доступных устройств ввода не найдено.")
        if errors:
            lines.append(
                f"Недоступно устройств: {len(errors)} (нет прав на /dev/input/event*)."
            )
        lines.append(
            "Решение: добавьте пользователя в группу input или установите udev-правило "
            "(см. README, раздел «Права доступа»)."
        )
        return lines, False
    return ["Платформа не поддерживается"], False
