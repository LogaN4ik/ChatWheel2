"""Клавиши и кнопки мыши: канонические имена, разбор комбинаций и карты кодов ОС.

Канонические имена не зависят от платформы, например:
    "ctrl", "shift", "alt", "super", "rightctrl", "enter", "esc",
    "f5", "a", "1", "minus", "pageup", "mouse_side".
"""
from __future__ import annotations

import re
from typing import Iterable

# ---------------------------------------------------------------------------
# Алиасы
# ---------------------------------------------------------------------------

MODIFIER_ALIASES: dict[str, str] = {
    "ctrl": "ctrl",
    "control": "ctrl",
    "ctl": "ctrl",
    "shift": "shift",
    "alt": "alt",
    "option": "alt",
    "opt": "alt",
    "super": "super",
    "win": "super",
    "windows": "super",
    "meta": "super",
    "cmd": "super",
    "command": "super",
    "leftctrl": "leftctrl",
    "lctrl": "leftctrl",
    "rightctrl": "rightctrl",
    "rctrl": "rightctrl",
    "leftshift": "leftshift",
    "lshift": "leftshift",
    "rightshift": "rightshift",
    "rshift": "rightshift",
    "leftalt": "leftalt",
    "lalt": "leftalt",
    "altgr": "rightalt",
    "rightalt": "rightalt",
    "ralt": "rightalt",
    "leftmeta": "leftmeta",
    "lmeta": "leftmeta",
    "leftsuper": "leftmeta",
    "rightmeta": "rightmeta",
    "rmeta": "rightmeta",
    "rightsuper": "rightmeta",
}

MOUSE_ALIASES: dict[str, str] = {
    "mouse_middle": "mouse_middle",
    "mbutton": "mouse_middle",
    "middle": "mouse_middle",
    "mouse_side": "mouse_side",
    "mouse_back": "mouse_side",
    "mouse4": "mouse_side",
    "xbutton1": "mouse_side",
    "mouse_extra": "mouse_extra",
    "mouse_forward": "mouse_extra",
    "mouse5": "mouse_extra",
    "xbutton2": "mouse_extra",
}

KEY_ALIASES: dict[str, str] = {
    "enter": "enter",
    "return": "enter",
    "esc": "esc",
    "escape": "esc",
    "backspace": "backspace",
    "back": "backspace",
    "bksp": "backspace",
    "tab": "tab",
    "space": "space",
    "spacebar": "space",
    "delete": "delete",
    "del": "delete",
    "insert": "insert",
    "ins": "insert",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "home": "home",
    "end": "end",
    "pageup": "pageup",
    "pgup": "pageup",
    "prior": "pageup",
    "pagedown": "pagedown",
    "pgdn": "pagedown",
    "pagedn": "pagedown",
    "next": "pagedown",
    "printscreen": "printscreen",
    "print": "printscreen",
    "prtsc": "printscreen",
    "pause": "pause",
    "break": "pause",
    "menu": "menu",
    "apps": "menu",
    "contextmenu": "menu",
    "capslock": "capslock",
    "caps": "capslock",
    "minus": "minus",
    "hyphen": "minus",
    "-": "minus",
    "equal": "equal",
    "equals": "equal",
    "=": "equal",
    "comma": "comma",
    ",": "comma",
    "period": "period",
    "dot": "period",
    ".": "period",
    "slash": "slash",
    "/": "slash",
    "backslash": "backslash",
    "\\": "backslash",
    "semicolon": "semicolon",
    ";": "semicolon",
    "apostrophe": "apostrophe",
    "quote": "apostrophe",
    "'": "apostrophe",
    "grave": "grave",
    "backtick": "grave",
    "`": "grave",
    "bracketleft": "bracketleft",
    "[": "bracketleft",
    "bracketright": "bracketright",
    "]": "bracketright",
}

MODIFIER_TOKENS = frozenset(MODIFIER_ALIASES.values())
MOUSE_TOKENS = frozenset(MOUSE_ALIASES.values())
FUNCTION_KEY_RE = re.compile(r"^f([1-9]|1\d|2[0-4])$")


class KeySpecError(ValueError):
    """Неизвестная клавиша или некорректная комбинация."""


def is_modifier(token: str) -> bool:
    return token in MODIFIER_TOKENS


def is_mouse_token(token: str) -> bool:
    return token in MOUSE_TOKENS


def canonical_key(token: str, *, allow_mouse: bool = False) -> str:
    """Привести имя клавиши к каноническому виду или бросить KeyError."""
    if not isinstance(token, str):
        raise KeySpecError(f"Ожидалась строка с именем клавиши, получено: {token!r}")
    raw = token.strip().lower().replace(" ", "").replace("\t", "")
    if not raw:
        raise KeySpecError("Пустое имя клавиши")
    if raw.startswith("key_"):
        raw = raw[4:]
    if raw in MODIFIER_ALIASES:
        return MODIFIER_ALIASES[raw]
    if allow_mouse and raw in MOUSE_ALIASES:
        return MOUSE_ALIASES[raw]
    if raw in KEY_ALIASES:
        return KEY_ALIASES[raw]
    if len(raw) == 1 and (raw.isascii() and (raw.isalpha() or raw.isdigit())):
        return raw
    m = FUNCTION_KEY_RE.match(raw)
    if m:
        return raw
    raise KeySpecError(f"Неизвестная клавиша: {token!r}")


def parse_combo(text: str) -> tuple[str, ...]:
    """Разобрать комбинацию вида ``"ctrl+shift+z"`` в кортеж канонических имён.

    Последний элемент — основная (не модификатор) клавиша.
    """
    if not isinstance(text, str) or not text.strip():
        raise KeySpecError("Пустая комбинация клавиш")
    raw = text.strip()
    parts = raw.split("+")
    if any(not p.strip() for p in parts):
        raise KeySpecError(f"Некорректная комбинация клавиш: {text!r}")
    tokens = [canonical_key(p) for p in parts]
    non_modifiers = [t for t in tokens if not is_modifier(t)]
    if len(non_modifiers) != 1:
        raise KeySpecError(
            f"Комбинация {text!r} должна содержать модификаторы и одну основную клавишу"
        )
    if is_modifier(tokens[-1]):
        raise KeySpecError(
            f"В комбинации {text!r} основная клавиша должна быть последней"
        )
    # Убираем дубли модификаторов, сохраняя порядок.
    modifiers: list[str] = []
    for t in tokens[:-1]:
        if t not in modifiers:
            modifiers.append(t)
    return tuple(modifiers + [tokens[-1]])


def parse_trigger(text: str) -> str:
    """Разобрать триггер колеса: одна клавиша или кнопка мыши."""
    if not isinstance(text, str) or not text.strip():
        raise KeySpecError("Пустой триггер")
    raw = text.strip()
    if "+" in raw:
        raise KeySpecError(
            "Триггером может быть только одна клавиша или кнопка мыши "
            f"(получено: {text!r})"
        )
    return canonical_key(raw, allow_mouse=True)


_PRETTY_NAMES: dict[str, str] = {
    "rightctrl": "Right Ctrl",
    "leftctrl": "Left Ctrl",
    "rightalt": "Right Alt",
    "leftalt": "Left Alt",
    "rightshift": "Right Shift",
    "leftshift": "Left Shift",
    "leftmeta": "Left Meta",
    "rightmeta": "Right Meta",
    "super": "Super / Win",
    "capslock": "CapsLock",
    "scrolllock": "ScrollLock",
    "enter": "Enter",
    "esc": "Esc",
    "backspace": "Backspace",
    "delete": "Delete",
    "insert": "Insert",
    "pageup": "Page Up",
    "pagedown": "Page Down",
    "printscreen": "Print Screen",
    "mouse_middle": "средняя кнопка мыши",
    "mouse_side": "боковая кнопка мыши",
    "mouse_extra": "дополнительная кнопка мыши",
}


def pretty_name(token: str) -> str:
    """Человекочитаемое имя клавиши для подсказок и трея."""
    if token in _PRETTY_NAMES:
        return _PRETTY_NAMES[token]
    if len(token) == 1:
        return token.upper()
    if FUNCTION_KEY_RE.match(token):
        return token.upper()
    return token.capitalize()


def combo_label(tokens: Iterable[str]) -> str:
    return "+".join(pretty_name(t) for t in tokens)


# ---------------------------------------------------------------------------
# Linux (evdev / ydotool): имена KEY_* / BTN_* из <linux/input-event-codes.h>
# ---------------------------------------------------------------------------

LINUX_EVDEV_NAMES: dict[str, str] = {
    "ctrl": "KEY_LEFTCTRL",
    "leftctrl": "KEY_LEFTCTRL",
    "rightctrl": "KEY_RIGHTCTRL",
    "shift": "KEY_LEFTSHIFT",
    "leftshift": "KEY_LEFTSHIFT",
    "rightshift": "KEY_RIGHTSHIFT",
    "alt": "KEY_LEFTALT",
    "leftalt": "KEY_LEFTALT",
    "rightalt": "KEY_RIGHTALT",
    "super": "KEY_LEFTMETA",
    "leftmeta": "KEY_LEFTMETA",
    "rightmeta": "KEY_RIGHTMETA",
    "enter": "KEY_ENTER",
    "esc": "KEY_ESC",
    "backspace": "KEY_BACKSPACE",
    "tab": "KEY_TAB",
    "space": "KEY_SPACE",
    "delete": "KEY_DELETE",
    "insert": "KEY_INSERT",
    "up": "KEY_UP",
    "down": "KEY_DOWN",
    "left": "KEY_LEFT",
    "right": "KEY_RIGHT",
    "home": "KEY_HOME",
    "end": "KEY_END",
    "pageup": "KEY_PAGEUP",
    "pagedown": "KEY_PAGEDOWN",
    "printscreen": "KEY_SYSRQ",
    "pause": "KEY_PAUSE",
    "menu": "KEY_COMPOSE",
    "capslock": "KEY_CAPSLOCK",
    "minus": "KEY_MINUS",
    "equal": "KEY_EQUAL",
    "comma": "KEY_COMMA",
    "period": "KEY_DOT",
    "slash": "KEY_SLASH",
    "backslash": "KEY_BACKSLASH",
    "semicolon": "KEY_SEMICOLON",
    "apostrophe": "KEY_APOSTROPHE",
    "grave": "KEY_GRAVE",
    "bracketleft": "KEY_LEFTBRACE",
    "bracketright": "KEY_RIGHTBRACE",
    "mouse_middle": "BTN_MIDDLE",
    "mouse_side": "BTN_SIDE",
    "mouse_extra": "BTN_EXTRA",
    **{f"f{n}": f"KEY_F{n}" for n in range(1, 25)},
    **{chr(c): f"KEY_{chr(c).upper()}" for c in range(ord("a"), ord("z") + 1)},
    **{str(d): f"KEY_{d}" for d in range(10)},
}


def linux_code(token: str) -> int:
    """Код клавиши Linux (evdev) для канонического имени."""
    try:
        name = LINUX_EVDEV_NAMES[token]
    except KeyError as exc:
        raise KeySpecError(f"Нет Linux-кода для клавиши: {token!r}") from exc
    try:
        from evdev import ecodes
    except ImportError as exc:  # pragma: no cover - зависит от окружения
        raise RuntimeError(
            "Для работы на Linux нужен пакет evdev (pip install evdev)"
        ) from exc
    return int(ecodes.ecodes[name])


# ---------------------------------------------------------------------------
# X11 / XWayland (xdotool): имена keysym
# ---------------------------------------------------------------------------

XDOTOOL_NAMES: dict[str, str] = {
    "ctrl": "ctrl",
    "leftctrl": "Control_L",
    "rightctrl": "Control_R",
    "shift": "shift",
    "leftshift": "Shift_L",
    "rightshift": "Shift_R",
    "alt": "alt",
    "leftalt": "Alt_L",
    "rightalt": "Alt_R",
    "super": "Super_L",
    "leftmeta": "Super_L",
    "rightmeta": "Super_R",
    "enter": "Return",
    "esc": "Escape",
    "backspace": "BackSpace",
    "tab": "Tab",
    "space": "space",
    "delete": "Delete",
    "insert": "Insert",
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "home": "Home",
    "end": "End",
    "pageup": "Prior",
    "pagedown": "Next",
    "printscreen": "Print",
    "pause": "Pause",
    "menu": "Menu",
    "capslock": "Caps_Lock",
    "minus": "minus",
    "equal": "equal",
    "comma": "comma",
    "period": "period",
    "slash": "slash",
    "backslash": "backslash",
    "semicolon": "semicolon",
    "apostrophe": "apostrophe",
    "grave": "grave",
    "bracketleft": "bracketleft",
    "bracketright": "bracketright",
    **{f"f{n}": f"F{n}" for n in range(1, 25)},
    **{chr(c): chr(c) for c in range(ord("a"), ord("z") + 1)},
    **{str(d): str(d) for d in range(10)},
}


def xdotool_names(tokens: Iterable[str]) -> list[str]:
    return [XDOTOOL_NAMES.get(t, t) for t in tokens]


# ---------------------------------------------------------------------------
# Windows (SendInput): виртуальные коды клавиш VK_*
# ---------------------------------------------------------------------------

WINDOWS_VK: dict[str, int] = {
    "ctrl": 0x11,  # VK_CONTROL
    "leftctrl": 0xA2,  # VK_LCONTROL
    "rightctrl": 0xA3,  # VK_RCONTROL
    "shift": 0x10,  # VK_SHIFT
    "leftshift": 0xA0,  # VK_LSHIFT
    "rightshift": 0xA1,  # VK_RSHIFT
    "alt": 0x12,  # VK_MENU
    "leftalt": 0xA4,  # VK_LMENU
    "rightalt": 0xA5,  # VK_RMENU
    "super": 0x5B,  # VK_LWIN
    "leftmeta": 0x5B,
    "rightmeta": 0x5C,  # VK_RWIN
    "enter": 0x0D,
    "esc": 0x1B,
    "backspace": 0x08,
    "tab": 0x09,
    "space": 0x20,
    "delete": 0x2E,
    "insert": 0x2D,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "printscreen": 0x2C,
    "pause": 0x13,
    "menu": 0x5D,
    "capslock": 0x14,
    "minus": 0xBD,
    "equal": 0xBB,
    "comma": 0xBC,
    "period": 0xBE,
    "slash": 0xBF,
    "backslash": 0xDC,
    "semicolon": 0xBA,
    "apostrophe": 0xDE,
    "grave": 0xC0,
    "bracketleft": 0xDB,
    "bracketright": 0xDD,
    **{f"f{n}": 0x6F + n for n in range(1, 25)},  # F1 = 0x70
    **{chr(c): ord(chr(c).upper()) for c in range(ord("a"), ord("z") + 1)},
    **{str(d): ord(str(d)) for d in range(10)},
}


def windows_vk(token: str) -> int:
    try:
        return WINDOWS_VK[token]
    except KeyError as exc:
        raise KeySpecError(f"Нет Windows VK-кода для клавиши: {token!r}") from exc
