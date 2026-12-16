"""Windows: глобальный триггер через низкоуровневые хуки клавиатуры и мыши."""
from __future__ import annotations

import ctypes
import sys
import threading

from PyQt6.QtCore import QObject, pyqtSignal

from ..keys import is_mouse_token, pretty_name, windows_vk

if sys.platform != "win32":
    raise ImportError("chatwheel2.backends.windows_trigger доступен только на Windows")

import ctypes.wintypes as wt  # noqa: E402

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14

WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C
WM_QUIT = 0x0012

LLKHF_INJECTED = 0x10
LLMHF_INJECTED = 0x01


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wt.DWORD),
        ("scanCode", wt.DWORD),
        ("flags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wt.POINT),
        ("mouseData", wt.DWORD),
        ("flags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)

user32.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD)
user32.SetWindowsHookExW.restype = wt.HHOOK
user32.CallNextHookEx.argtypes = (wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM)
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = (wt.HHOOK,)
user32.UnhookWindowsHookEx.restype = wt.BOOL
user32.GetMessageW.argtypes = (ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT)
user32.GetMessageW.restype = ctypes.c_int
user32.TranslateMessage.argtypes = (ctypes.POINTER(wt.MSG),)
user32.DispatchMessageW.argtypes = (ctypes.POINTER(wt.MSG),)
user32.PostThreadMessageW.argtypes = (wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM)
user32.PostThreadMessageW.restype = wt.BOOL
kernel32.GetModuleHandleW.argtypes = (wt.LPCWSTR,)
kernel32.GetModuleHandleW.restype = wt.HMODULE
kernel32.GetCurrentThreadId.restype = wt.DWORD


class WindowsTriggerListener(QObject):
    """Хук WH_KEYBOARD_LL / WH_MOUSE_LL в отдельном потоке с очередью сообщений."""

    activated = pyqtSignal()
    deactivated = pyqtSignal()
    warning = pyqtSignal(str)

    def __init__(self, trigger: str, *, parent: QObject | None = None):
        super().__init__(parent)
        self._trigger = trigger
        self._is_mouse = is_mouse_token(trigger)
        self._vk = 0 if self._is_mouse else windows_vk(trigger)
        self._mouse_button = trigger if self._is_mouse else ""
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready = threading.Event()
        self._error: str | None = None
        self._down = False
        self._lock = threading.Lock()
        # Ссылки на callback-объекты обязаны жить всё время работы хука.
        self._kb_proc = HOOKPROC(self._keyboard_proc)
        self._mouse_proc = HOOKPROC(self._mouse_proc)

    @property
    def trigger(self) -> str:
        return self._trigger

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._ready.clear()
        self._error = None
        self._down = False
        self._thread = threading.Thread(
            target=self._run, name="chatwheel2-win-hook", daemon=True
        )
        self._thread.start()
        self._ready.wait(timeout=2.0)
        if self._error:
            self.warning.emit(self._error)

    def stop(self) -> None:
        tid = self._thread_id
        if tid:
            try:
                user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.5)
        self._thread = None
        self._thread_id = 0

    # ------------------------------------------------------------------
    def _emit_press(self) -> None:
        with self._lock:
            if self._down:
                return
            self._down = True
        self.activated.emit()

    def _emit_release(self) -> None:
        with self._lock:
            if not self._down:
                return
            self._down = False
        self.deactivated.emit()

    def _keyboard_proc(self, n_code: int, w_param: int, l_param: int) -> int:
        try:
            if n_code >= 0:
                kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not (kb.flags & LLKHF_INJECTED) and kb.vkCode == self._vk:
                    if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                        self._emit_press()
                    elif w_param in (WM_KEYUP, WM_SYSKEYUP):
                        self._emit_release()
        except Exception:
            pass
        return int(user32.CallNextHookEx(None, n_code, w_param, l_param))

    def _mouse_proc(self, n_code: int, w_param: int, l_param: int) -> int:
        try:
            if n_code >= 0:
                ms = ctypes.cast(l_param, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                if not (ms.flags & LLMHF_INJECTED):
                    if self._mouse_button == "mouse_middle":
                        if w_param == WM_MBUTTONDOWN:
                            self._emit_press()
                        elif w_param == WM_MBUTTONUP:
                            self._emit_release()
                    else:
                        wanted = 1 if self._mouse_button == "mouse_side" else 2
                        xbutton = (ms.mouseData >> 16) & 0xFFFF
                        if xbutton == wanted:
                            if w_param == WM_XBUTTONDOWN:
                                self._emit_press()
                            elif w_param == WM_XBUTTONUP:
                                self._emit_release()
        except Exception:
            pass
        return int(user32.CallNextHookEx(None, n_code, w_param, l_param))

    def _run(self) -> None:
        hmod = kernel32.GetModuleHandleW(None)
        kbd_hook = None
        mouse_hook = None
        try:
            if self._is_mouse:
                mouse_hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._mouse_proc, hmod, 0)
                if not mouse_hook:
                    self._error = (
                        "Не удалось установить хук мыши "
                        f"(код Windows {ctypes.get_last_error()})"
                    )
                    return
            else:
                kbd_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_proc, hmod, 0)
                if not kbd_hook:
                    self._error = (
                        "Не удалось установить хук клавиатуры "
                        f"(код Windows {ctypes.get_last_error()})"
                    )
                    return
            self._thread_id = int(kernel32.GetCurrentThreadId())
            self._ready.set()
            msg = wt.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if kbd_hook:
                user32.UnhookWindowsHookEx(kbd_hook)
            if mouse_hook:
                user32.UnhookWindowsHookEx(mouse_hook)
            self._thread_id = 0
            self._ready.set()


def describe_trigger(trigger: str) -> str:
    if is_mouse_token(trigger):
        return f"{pretty_name(trigger)} (хук мыши Windows, без внешних зависимостей)"
    return (
        f"{pretty_name(trigger)} (VK 0x{windows_vk(trigger):02X}, "
        "низкоуровневый хук клавиатуры Windows)"
    )
