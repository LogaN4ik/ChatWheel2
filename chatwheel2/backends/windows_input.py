"""Windows: синтетический ввод через SendInput (ctypes, без внешних зависимостей)."""
from __future__ import annotations

import sys
import time

from ..keys import windows_vk
from .base import Injector, InjectorError

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_EXTENDEDKEY = 0x0001

VK_RETURN = 0x0D
VK_TAB = 0x09

# Клавиши, для которых нужен флаг KEYEVENTF_EXTENDEDKEY.
EXTENDED_VKS = frozenset(
    {
        0x21,  # Page Up
        0x22,  # Page Down
        0x23,  # End
        0x24,  # Home
        0x25,  # Left
        0x26,  # Up
        0x27,  # Right
        0x28,  # Down
        0x2D,  # Insert
        0x2E,  # Delete
        0x2C,  # Print Screen
        0x90,  # Num Lock
        0x6F,  # Divide (numpad)
        0x5B,  # LWin
        0x5C,  # RWin
        0x5D,  # Apps / Menu
        0xA3,  # Right Ctrl
        0xA5,  # Right Alt
    }
)

if sys.platform == "win32":
    import ctypes
    import ctypes.wintypes as wt

    _ULONG_PTR = ctypes.c_size_t

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wt.WORD),
            ("wScan", wt.WORD),
            ("dwFlags", wt.DWORD),
            ("time", wt.DWORD),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wt.LONG),
            ("dy", wt.LONG),
            ("mouseData", wt.DWORD),
            ("dwFlags", wt.DWORD),
            ("time", wt.DWORD),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.SendInput.argtypes = (wt.UINT, ctypes.POINTER(_INPUT), ctypes.c_int)
    _user32.SendInput.restype = wt.UINT
    _INPUT_SIZE = ctypes.sizeof(_INPUT)

    def _make_input(vk: int = 0, scan: int = 0, flags: int = 0) -> "_INPUT":
        inp = _INPUT()
        inp.type = INPUT_KEYBOARD
        inp.u.ki = _KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
        return inp

    def _send_inputs(inputs: list["_INPUT"]) -> None:
        if not inputs:
            return
        arr_type = _INPUT * len(inputs)
        arr = arr_type(*inputs)
        sent = _user32.SendInput(len(inputs), arr, _INPUT_SIZE)
        if sent != len(inputs):
            raise InjectorError(
                f"SendInput не сработал (ошибка Windows {ctypes.get_last_error()})"
            )


class SendInputInjector:
    """Ввод текста и горячих клавиш в активное окно Windows."""

    name = "SendInput (Windows)"

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise InjectorError("SendInputInjector доступен только на Windows")

    def type_text(self, text: str, *, sensitive: bool = False) -> None:
        if not text:
            return
        events: list["_INPUT"] = []

        def flush() -> None:
            if events:
                _send_inputs(events)
                events.clear()
                time.sleep(0.002)

        i = 0
        n = len(text)
        while i < n:
            ch = text[i]
            if ch == "\r":
                # CRLF и одиночный CR → Enter
                if i + 1 < n and text[i + 1] == "\n":
                    i += 1
                events.append(_make_input(vk=VK_RETURN))
                events.append(_make_input(vk=VK_RETURN, flags=KEYEVENTF_KEYUP))
            elif ch == "\n":
                events.append(_make_input(vk=VK_RETURN))
                events.append(_make_input(vk=VK_RETURN, flags=KEYEVENTF_KEYUP))
            elif ch == "\t":
                events.append(_make_input(vk=VK_TAB))
                events.append(_make_input(vk=VK_TAB, flags=KEYEVENTF_KEYUP))
            else:
                data = ch.encode("utf-16-le")
                for j in range(0, len(data), 2):
                    unit = data[j] | (data[j + 1] << 8)
                    events.append(_make_input(scan=unit, flags=KEYEVENTF_UNICODE))
                    events.append(
                        _make_input(scan=unit, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)
                    )
            i += 1
            if len(events) >= 128:
                flush()
        flush()

    def send_hotkey(self, tokens: tuple[str, ...] | list[str]) -> None:
        if not tokens:
            return
        try:
            vks = [windows_vk(t) for t in tokens]
        except Exception as exc:
            raise InjectorError(str(exc)) from exc

        def down(vk: int) -> "_INPUT":
            flags = KEYEVENTF_EXTENDEDKEY if vk in EXTENDED_VKS else 0
            return _make_input(vk=vk, flags=flags)

        def up(vk: int) -> "_INPUT":
            flags = KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED_VKS else 0)
            return _make_input(vk=vk, flags=flags)

        modifiers, key = vks[:-1], vks[-1]
        if modifiers:
            _send_inputs([down(vk) for vk in modifiers])
            time.sleep(0.012)
        try:
            _send_inputs([down(key)])
            time.sleep(0.018)
            _send_inputs([up(key)])
            time.sleep(0.008)
        finally:
            if modifiers:
                _send_inputs([up(vk) for vk in reversed(modifiers)])

    def close(self) -> None:
        return None
