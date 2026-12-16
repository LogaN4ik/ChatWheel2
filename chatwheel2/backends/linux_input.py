"""Linux: синтетический ввод через ydotool (uinput, работает и в Wayland)
и xdotool (X11 / XWayland)."""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from ..keys import linux_code, xdotool_names
from .base import Injector, InjectorError


def _runtime_dir() -> Path:
    for cand in (os.environ.get("XDG_RUNTIME_DIR"), tempfile.gettempdir()):
        if cand and os.path.isdir(cand):
            return Path(cand)
    return Path(tempfile.gettempdir())


def _socket_alive(path: str) -> bool:
    """Проверить, что unix-сокет существует и принимает соединения."""
    if not path or not os.path.exists(path):
        return False
    for sock_type in (socket.SOCK_DGRAM, socket.SOCK_STREAM):
        sock = socket.socket(socket.AF_UNIX, sock_type)
        try:
            sock.settimeout(0.25)
            sock.connect(path)
            return True
        except OSError:
            continue
        finally:
            sock.close()
    return False


def _run(
    cmd: list[str],
    *,
    env: dict[str, str] | None = None,
    input_text: str | None = None,
    timeout: float = 30.0,
) -> subprocess.CompletedProcess[str]:
    try:
        res = subprocess.run(
            cmd,
            input=input_text,
            text=True,
            capture_output=True,
            timeout=timeout,
            env=env,
        )
    except FileNotFoundError as exc:
        raise InjectorError(f"Не найдена программа: {cmd[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise InjectorError(f"Превышено время ожидания команды {cmd[0]}") from exc
    if res.returncode != 0:
        msg = (res.stderr or res.stdout or "").strip() or f"код возврата {res.returncode}"
        raise InjectorError(f"{cmd[0]}: {msg.splitlines()[-1]}")
    return res


def _is_direct_typable(text: str) -> bool:
    """ydotool type (через uinput) надёжно вводит только печатный ASCII."""
    return bool(text) and all(" " <= ch <= "~" for ch in text)


class YdotoolInjector:
    """Ввод через виртуальное устройство uinput (ydotool).

    Работает в Wayland и X11, в том числе в нативных Wayland-приложениях.
    Для не-ASCII текста (кириллица и т.п.) используется временный
    буфер обмена wl-copy + Ctrl+V с восстановлением прежнего содержимого.
    """

    name = "ydotool (uinput)"

    def __init__(
        self,
        socket_path: str,
        owned_process: subprocess.Popen[bytes] | None = None,
        ready_at: float = 0.0,
    ):
        self._socket = socket_path
        self._owned_process = owned_process
        self._ready_at = ready_at
        self._env = {**os.environ, "YDOTOOL_SOCKET": socket_path}
        self._wl_copy = shutil.which("wl-copy")
        self._wl_paste = shutil.which("wl-paste")

    # -- внутреннее -----------------------------------------------------
    def _run(self, cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
        # Свежезапущенному ydotoold нужно около секунды, чтобы uinput-устройство
        # стало доступно композитору. Ждём только при первом использовании.
        delay = self._ready_at - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        env = kwargs.pop("env", None) or self._env
        return _run(cmd, env=env, **kwargs)

    def _paste_clipboard(self) -> str | None:
        if not self._wl_paste:
            return None
        try:
            res = subprocess.run(
                [self._wl_paste, "-n", "-t", "text/plain;charset=utf-8"],
                capture_output=True,
                text=True,
                timeout=0.7,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if res.returncode != 0:
            return None
        return res.stdout

    def _copy_clipboard(self, text: str, *, sensitive: bool = False) -> None:
        if not self._wl_copy:
            raise InjectorError("Не найден wl-copy (пакет wl-clipboard)")
        cmd = [self._wl_copy]
        if sensitive:
            cmd.append("--sensitive")
        try:
            # stdout/stderr обязательно в DEVNULL: wl-copy оставляет фоновый
            # процесс-владелец буфера, и с pipe он держал бы его открытым.
            res = subprocess.run(
                cmd,
                input=text,
                text=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2.0,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise InjectorError(f"wl-copy: {exc}") from exc
        if res.returncode != 0:
            raise InjectorError(f"wl-copy завершился с кодом {res.returncode}")

    def _type_via_clipboard(self, text: str, *, sensitive: bool = False) -> None:
        if not self._wl_copy or not self._wl_paste:
            raise InjectorError(
                "Для ввода не-ASCII текста в Wayland нужны wl-copy и wl-paste "
                "(установите пакет wl-clipboard)"
            )
        old = self._paste_clipboard()
        self._copy_clipboard(text, sensitive=sensitive)
        time.sleep(0.12)
        try:
            self.send_hotkey(("ctrl", "v"))
            time.sleep(0.30)
        finally:
            try:
                if old is not None:
                    self._copy_clipboard(old)
                else:
                    subprocess.run(
                        [self._wl_copy, "--clear"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=1.0,
                    )
            except Exception:
                pass

    # -- интерфейс Injector --------------------------------------------
    def type_text(self, text: str, *, sensitive: bool = False) -> None:
        if not text:
            return
        if _is_direct_typable(text):
            # Передаём текст через stdin, чтобы пароль не попал в список процессов.
            self._run(
                ["ydotool", "type", "-f", "-", "-d", "2", "-H", "2"],
                input_text=text,
            )
        else:
            self._type_via_clipboard(text, sensitive=sensitive)

    def send_hotkey(self, tokens: tuple[str, ...] | list[str]) -> None:
        if not tokens:
            return
        try:
            codes = [linux_code(t) for t in tokens]
        except Exception as exc:
            raise InjectorError(str(exc)) from exc
        args = ["ydotool", "key", "-d", "8"]
        for code in codes[:-1]:
            args.append(f"{code}:1")
        args.append(f"{codes[-1]}:1")
        args.append(f"{codes[-1]}:0")
        for code in reversed(codes[:-1]):
            args.append(f"{code}:0")
        self._run(args, timeout=10.0)

    def close(self) -> None:
        proc = self._owned_process
        self._owned_process = None
        if proc is None:
            return
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        try:
            if os.path.exists(self._socket):
                os.unlink(self._socket)
        except OSError:
            pass

    def __del__(self) -> None:  # pragma: no cover
        try:
            self.close()
        except Exception:
            pass


def create_ydotool_injector() -> tuple[YdotoolInjector | None, list[str]]:
    """Найти работающий ydotoold или запустить собственный экземпляр."""
    notes: list[str] = []
    if not shutil.which("ydotool"):
        notes.append("ydotool не установлен (нужен пакет ydotool)")
        return None, notes

    env_sock = os.environ.get("YDOTOOL_SOCKET", "")
    if env_sock:
        if _socket_alive(env_sock):
            return YdotoolInjector(env_sock), notes
        notes.append(f"YDOTOOL_SOCKET={env_sock} недоступен")

    runtime = _runtime_dir()
    system_sock = str(runtime / ".ydotool_socket")
    if _socket_alive(system_sock):
        return YdotoolInjector(system_sock), notes

    own_sock = str(runtime / "chatwheel2-ydotool.sock")
    if _socket_alive(own_sock):
        return YdotoolInjector(own_sock), notes

    ydotoold = shutil.which("ydotoold")
    if not ydotoold:
        notes.append("ydotoold не найден")
        return None, notes

    uinput = "/dev/uinput"
    if os.path.exists(uinput) and not os.access(uinput, os.W_OK):
        notes.append(
            "нет прав на /dev/uinput (нужно udev-правило или группа input — см. README)"
        )
        return None, notes

    log_path = runtime / "chatwheel2-ydotoold.log"
    try:
        log_fh: int | object = open(log_path, "wb")
    except OSError:
        log_fh = subprocess.DEVNULL
    try:
        proc = subprocess.Popen(
            [ydotoold, "-p", own_sock, "-P", "0600"],
            stdin=subprocess.DEVNULL,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )
    except OSError as exc:
        notes.append(f"не удалось запустить ydotoold: {exc}")
        return None, notes
    finally:
        if hasattr(log_fh, "close"):
            try:
                log_fh.close()  # type: ignore[union-attr]
            except OSError:
                pass

    deadline = time.monotonic() + 2.5
    while time.monotonic() < deadline:
        if _socket_alive(own_sock):
            # Не блокируем запуск GUI: первая инъекция сама подождёт готовности.
            return (
                YdotoolInjector(
                    own_sock,
                    owned_process=proc,
                    ready_at=time.monotonic() + 1.4,
                ),
                notes,
            )
        if proc.poll() is not None:
            break
        time.sleep(0.05)

    if proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=1.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    detail = ""
    try:
        detail = log_path.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-1]
    except Exception:
        pass
    notes.append("ydotoold не запустился" + (f": {detail}" if detail else ""))
    return None, notes


class XdotoolInjector:
    """Ввод через xdotool. Работает в X11 и в XWayland-приложениях."""

    name = "xdotool (X11)"

    def __init__(self) -> None:
        if not os.environ.get("DISPLAY"):
            raise InjectorError("xdotool требует DISPLAY (X11)")
        self._xclip = shutil.which("xclip")
        self._xsel = shutil.which("xsel")

    def _run(self, cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
        return _run(cmd, **kwargs)

    # -- буфер обмена X11 (только если установлены xclip/xsel) -----------
    def _clipboard_read(self) -> str | None:
        try:
            if self._xclip:
                res = subprocess.run(
                    [self._xclip, "-selection", "clipboard", "-o"],
                    capture_output=True,
                    text=True,
                    timeout=0.6,
                )
                return res.stdout if res.returncode == 0 else None
            if self._xsel:
                res = subprocess.run(
                    [self._xsel, "--clipboard", "--output"],
                    capture_output=True,
                    text=True,
                    timeout=0.6,
                )
                return res.stdout if res.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            return None
        return None

    def _clipboard_write(self, text: str) -> None:
        if self._xclip:
            subprocess.run(
                [self._xclip, "-selection", "clipboard"],
                input=text,
                text=True,
                capture_output=True,
                timeout=1.5,
            )
        elif self._xsel:
            subprocess.run(
                [self._xsel, "--clipboard", "--input"],
                input=text,
                text=True,
                capture_output=True,
                timeout=1.5,
            )
        else:
            raise InjectorError("Нужен xclip или xsel")

    def _type_via_clipboard(self, text: str) -> None:
        old = self._clipboard_read()
        self._clipboard_write(text)
        time.sleep(0.08)
        try:
            self.send_hotkey(("ctrl", "v"))
            time.sleep(0.25)
        finally:
            try:
                self._clipboard_write(old if old is not None else "")
            except Exception:
                pass

    # -- интерфейс Injector --------------------------------------------
    def type_text(self, text: str, *, sensitive: bool = False) -> None:
        if not text:
            return
        if _is_direct_typable(text):
            self._run(
                ["xdotool", "type", "--clearmodifiers", "--delay", "6", "--", text]
            )
        elif self._xclip or self._xsel:
            self._type_via_clipboard(text)
        else:
            # xdotool сам умеет Unicode через переназначение клавиш,
            # но некоторые раскладки могут искажать символы.
            self._run(
                ["xdotool", "type", "--clearmodifiers", "--delay", "8", "--", text]
            )

    def send_hotkey(self, tokens: tuple[str, ...] | list[str]) -> None:
        if not tokens:
            return
        names = xdotool_names(tokens)
        self._run(["xdotool", "key", "--clearmodifiers", "+".join(names)])

    def close(self) -> None:
        return None


def create_xdotool_injector() -> tuple[XdotoolInjector | None, list[str]]:
    notes: list[str] = []
    if not shutil.which("xdotool"):
        notes.append("xdotool не установлен")
        return None, notes
    if not os.environ.get("DISPLAY"):
        notes.append("переменная DISPLAY не задана")
        return None, notes
    try:
        return XdotoolInjector(), notes
    except InjectorError as exc:
        notes.append(str(exc))
        return None, notes


def is_wayland_session() -> bool:
    session = (os.environ.get("XDG_SESSION_TYPE") or "").lower()
    return session == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))


def create_linux_injector() -> tuple[Injector, list[str]]:
    """Выбрать лучший доступный способ ввода для текущей сессии."""
    notes: list[str] = []
    if is_wayland_session():
        inj, yn = create_ydotool_injector()
        notes.extend(yn)
        if inj is not None:
            return inj, notes
        x, xn = create_xdotool_injector()
        notes.extend(xn)
        if x is not None:
            notes.append(
                "Запасной вариант xdotool: ввод работает только в X11/XWayland-приложениях, "
                "но не в нативных Wayland-окнах"
            )
            return x, notes
    else:
        x, xn = create_xdotool_injector()
        notes.extend(xn)
        if x is not None:
            return x, notes
        inj, yn = create_ydotool_injector()
        notes.extend(yn)
        if inj is not None:
            return inj, notes
    return _null_injector(notes), notes


def _null_injector(notes: list[str]) -> Injector:
    from .base import NullInjector

    reason = "Нет доступного способа синтетического ввода: " + "; ".join(notes or ["причина неизвестна"])
    return NullInjector(reason)
