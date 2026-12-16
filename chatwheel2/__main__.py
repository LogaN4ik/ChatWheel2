"""Точка входа: python -m chatwheel2 [опции]."""
from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import tempfile

from . import APP_NAME, __version__

DEFAULT_CONFIG = "~/.config/chatwheel2/config.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chatwheel2",
        description=(
            "ChatWheel2 — радиальное меню быстрых действий (копировать, вставить, "
            "вырезать, пароль, Enter, Ctrl+Z/Ctrl+Y и др.) для Linux и Windows."
        ),
    )
    parser.add_argument(
        "--config",
        metavar="PATH",
        default=None,
        help=f"путь к config.json (по умолчанию {DEFAULT_CONFIG} или %%APPDATA%%\\ChatWheel2\\config.json)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="проверить окружение и конфигурацию, вывести отчёт и выйти",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="сразу показать колесо после запуска (для проверки)",
    )
    parser.add_argument("--debug", action="store_true", help="подробный лог в stderr")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    return parser


def _run_check(config_path: str | None) -> int:
    from .app import diagnostics_lines
    from .backends import create_injector
    from .config import ConfigError, load_config

    try:
        config, path = load_config(config_path)
    except ConfigError as exc:
        print(f"Ошибка конфигурации: {exc}", file=sys.stderr)
        return 1
    injector, notes = create_injector()
    try:
        lines, ok = diagnostics_lines(config, path, injector, notes)
        print("\n".join(lines))
        return 0 if ok else 1
    finally:
        try:
            injector.close()
        except Exception:
            pass


def _acquire_instance_lock():
    from PyQt6.QtCore import QLockFile, QStandardPaths

    location = (
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.RuntimeLocation)
        or QStandardPaths.writableLocation(QStandardPaths.StandardLocation.TempLocation)
        or tempfile.gettempdir()
    )
    lock = QLockFile(os.path.join(location, "chatwheel2.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(150):
        return None
    return lock


def _run_gui(args: argparse.Namespace) -> int:
    from PyQt6.QtWidgets import QApplication, QMessageBox

    from .app import ChatWheelRuntime
    from .config import ConfigError
    from .icons import make_app_icon

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(make_app_icon())

    lock = _acquire_instance_lock()
    if lock is None:
        print(f"{APP_NAME} уже запущен (этот же пользователь).", file=sys.stderr)
        return 1

    # Ctrl+C в терминале корректно завершает приложение.
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    from PyQt6.QtCore import QTimer

    interrupt_timer = QTimer()
    interrupt_timer.setInterval(250)
    interrupt_timer.timeout.connect(lambda: None)
    interrupt_timer.start()

    try:
        try:
            runtime = ChatWheelRuntime(
                app, config_path=args.config, show_on_start=args.show
            )
        except ConfigError as exc:
            QMessageBox.critical(
                None,
                APP_NAME,
                f"Ошибка конфигурации:\n{exc}\n\n"
                "Исправьте файл или удалите его — при следующем запуске будет создан "
                "конфиг по умолчанию.",
            )
            return 1
        return int(app.exec())
    finally:
        try:
            lock.unlock()
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if sys.platform not in ("linux", "win32"):
        print(f"{APP_NAME}: поддерживаются только Linux и Windows.", file=sys.stderr)
        return 2

    if args.check:
        return _run_check(args.config)
    return _run_gui(args)


if __name__ == "__main__":
    raise SystemExit(main())
