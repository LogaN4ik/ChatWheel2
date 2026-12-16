"""Общие интерфейсы платформенных бэкендов."""
from __future__ import annotations

from typing import Protocol, runtime_checkable


class InjectorError(RuntimeError):
    """Ошибка синтетического ввода (ydotool/xdotool/SendInput)."""


@runtime_checkable
class Injector(Protocol):
    name: str

    def type_text(self, text: str, *, sensitive: bool = False) -> None: ...

    def send_hotkey(self, tokens: tuple[str, ...] | list[str]) -> None: ...

    def close(self) -> None: ...


class NullInjector:
    """Заглушка, если ни один способ ввода недоступен."""

    name = "недоступен"

    def __init__(self, reason: str):
        self.reason = reason

    def type_text(self, text: str, *, sensitive: bool = False) -> None:
        raise InjectorError(self.reason)

    def send_hotkey(self, tokens: tuple[str, ...] | list[str]) -> None:
        raise InjectorError(self.reason)

    def close(self) -> None:
        return None
