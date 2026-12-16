"""Выполнение действий колеса через инжектор ввода."""
from __future__ import annotations

import subprocess
import sys
from typing import Callable

from .backends.base import Injector, InjectorError, NullInjector
from .config import ActionSpec
from .keys import parse_combo, KeySpecError

__all__ = ["ActionError", "ActionExecutor", "Injector", "InjectorError", "NullInjector", "run_command"]


class ActionError(RuntimeError):
    """Действие не может быть выполнено (понятное пользователю сообщение)."""


def run_command(command: str) -> None:
    """Запустить команду в фоне, не блокируя приложение."""
    kwargs: dict = {
        "shell": True,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
            subprocess, "DETACHED_PROCESS", 0
        )
    else:
        kwargs["start_new_session"] = True
    try:
        subprocess.Popen(command, **kwargs)
    except OSError as exc:
        raise ActionError(f"Не удалось запустить команду: {exc}") from exc


class ActionExecutor:
    """Превращает ActionSpec в вызовы инжектора или запуск команды."""

    def __init__(self, injector: Injector, command_runner: Callable[[str], None] | None = None):
        self.injector = injector
        self.command_runner = command_runner or run_command

    def execute(self, action: ActionSpec) -> None:
        try:
            if action.type == "hotkey":
                tokens = parse_combo(action.keys or "")
                self.injector.send_hotkey(tokens)
            elif action.type == "text":
                if not action.text:
                    raise ActionError(f"Действие «{action.label}»: не задан текст")
                self.injector.type_text(action.text)
            elif action.type == "password":
                value = action.value if action.value is not None else action.text
                if not value:
                    raise ActionError(
                        f"Действие «{action.label}»: пароль не задан. "
                        "Откройте config.json и заполните поле \"value\"."
                    )
                self.injector.type_text(value, sensitive=True)
            elif action.type == "command":
                if not action.command:
                    raise ActionError(f"Действие «{action.label}»: не задана команда")
                self.command_runner(action.command)
            else:  # pragma: no cover - защита от невалидного конфига
                raise ActionError(f"Неизвестный тип действия: {action.type!r}")
        except ActionError:
            raise
        except (InjectorError, KeySpecError) as exc:
            raise ActionError(f"Действие «{action.label}» не выполнено: {exc}") from exc
        except Exception as exc:  # прочие ошибки бэкенда
            raise ActionError(f"Действие «{action.label}» не выполнено: {exc}") from exc
