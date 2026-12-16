"""Конфигурация ChatWheel2: загрузка, проверка, значения по умолчанию."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import APP_NAME
from .keys import KeySpecError
from .keys import parse_combo, parse_trigger, pretty_name

DEFAULT_TRIGGER = "rightctrl"
DEFAULT_EXECUTE_DELAY_MS = 160
DEFAULT_SCALE = 1.0
DEFAULT_DIM = 92
MAX_ACTIONS = 16

ACTION_TYPES = ("hotkey", "text", "password", "command")

# Иконки по умолчанию для типов действий.
DEFAULT_ICON_BY_TYPE = {
    "hotkey": "bolt",
    "text": "text",
    "password": "key",
    "command": "terminal",
}

DEFAULT_ACTIONS: list[dict[str, Any]] = [
    {"id": "copy", "label": "Копировать", "icon": "copy", "type": "hotkey", "keys": "ctrl+c"},
    {"id": "paste", "label": "Вставить", "icon": "paste", "type": "hotkey", "keys": "ctrl+v"},
    {"id": "cut", "label": "Вырезать", "icon": "cut", "type": "hotkey", "keys": "ctrl+x"},
    {"id": "undo", "label": "Отменить", "icon": "undo", "type": "hotkey", "keys": "ctrl+z"},
    {"id": "redo", "label": "Повторить", "icon": "redo", "type": "hotkey", "keys": "ctrl+y"},
    {"id": "enter", "label": "Enter", "icon": "enter", "type": "hotkey", "keys": "enter"},
    {"id": "password", "label": "Пароль", "icon": "key", "type": "password", "value": ""},
    {"id": "select_all", "label": "Выделить всё", "icon": "select_all", "type": "hotkey", "keys": "ctrl+a"},
]


class ConfigError(ValueError):
    """Ошибка в файле конфигурации."""


@dataclass
class ActionSpec:
    id: str
    label: str
    icon: str
    type: str
    keys: str | None = None
    text: str | None = None
    value: str | None = None
    command: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "label": self.label,
            "icon": self.icon,
            "type": self.type,
        }
        if self.type == "hotkey":
            data["keys"] = self.keys or ""
        elif self.type == "text":
            data["text"] = self.text or ""
        elif self.type == "password":
            data["value"] = self.value if self.value is not None else ""
        elif self.type == "command":
            data["command"] = self.command or ""
        return data


@dataclass
class Appearance:
    scale: float = DEFAULT_SCALE
    dim: int = DEFAULT_DIM


@dataclass
class Config:
    trigger: str = DEFAULT_TRIGGER
    execute_delay_ms: int = DEFAULT_EXECUTE_DELAY_MS
    appearance: Appearance = field(default_factory=Appearance)
    actions: list[ActionSpec] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Config":
        cfg = cls()
        _config_from_dict(data, cfg)
        return cfg

    @property
    def trigger_label(self) -> str:
        return pretty_name(self.trigger)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": 1,
            "trigger": self.trigger,
            "execute_delay_ms": self.execute_delay_ms,
            "appearance": {
                "scale": round(self.appearance.scale, 3),
                "dim": int(self.appearance.dim),
            },
            "actions": [a.to_dict() for a in self.actions],
        }

    def save(self, path: str | os.PathLike[str]) -> None:
        path = Path(path)
        write_private_json(path, self.to_dict())


def default_config() -> Config:
    cfg = Config.from_dict(
        {
            "trigger": DEFAULT_TRIGGER,
            "execute_delay_ms": DEFAULT_EXECUTE_DELAY_MS,
            "appearance": {"scale": DEFAULT_SCALE, "dim": DEFAULT_DIM},
            "actions": DEFAULT_ACTIONS,
        }
    )
    return cfg


def default_config_path() -> Path:
    """Путь к config.json: ~/.config/chatwheel2 на Linux, %APPDATA%\\ChatWheel2 на Windows."""
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_NAME / "config.json"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "chatwheel2" / "config.json"


def write_private_json(path: Path, data: Any) -> None:
    """Атомарно записать JSON; на POSIX выставить права 0600 (в паролях!)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass
    fd, tmp_name = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        if os.name != "nt":
            os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def load_config(path: str | os.PathLike[str] | None = None) -> tuple[Config, Path]:
    """Загрузить конфиг. Если файла нет — создать со значениями по умолчанию."""
    cfg_path = Path(path).expanduser() if path else default_config_path()
    if not cfg_path.exists():
        cfg = default_config()
        cfg.save(cfg_path)
        return cfg, cfg_path
    try:
        raw = cfg_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"Не удалось прочитать {cfg_path}: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigError(
            f"Некорректный JSON в {cfg_path}: строка {exc.lineno}, столбец {exc.colno}: {exc.msg}"
        ) from exc
    if not isinstance(data, dict):
        raise ConfigError(f"Корень конфига {cfg_path} должен быть объектом JSON")
    return Config.from_dict(data), cfg_path


def _parse_action(raw: Any, index: int, seen_ids: set[str]) -> ActionSpec:
    where = f"actions[{index}]"
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: ожидался объект")
    atype = raw.get("type")
    if not isinstance(atype, str) or atype not in ACTION_TYPES:
        raise ConfigError(
            f"{where}: поле 'type' должно быть одним из: {', '.join(ACTION_TYPES)}"
        )
    label = raw.get("label")
    if not isinstance(label, str) or not label.strip():
        raise ConfigError(f"{where}: поле 'label' должно быть непустой строкой")
    label = label.strip()

    aid = raw.get("id")
    if aid is None:
        aid = f"action_{index + 1}"
    if not isinstance(aid, str) or not aid.strip():
        raise ConfigError(f"{where}: поле 'id' должно быть непустой строкой")
    aid = aid.strip()
    if aid in seen_ids:
        raise ConfigError(f"{where}: повторяющийся id действия: {aid!r}")
    seen_ids.add(aid)

    icon = raw.get("icon")
    if icon is None:
        icon = DEFAULT_ICON_BY_TYPE[atype]
    if not isinstance(icon, str) or not icon.strip():
        raise ConfigError(f"{where}: поле 'icon' должно быть непустой строкой")
    icon = icon.strip()

    spec = ActionSpec(id=aid, label=label, icon=icon, type=atype)

    if atype == "hotkey":
        keys = raw.get("keys")
        if not isinstance(keys, str) or not keys.strip():
            raise ConfigError(f"{where} ({aid}): для type='hotkey' нужно поле 'keys'")
        try:
            parse_combo(keys)
        except KeySpecError as exc:
            raise ConfigError(f"{where} ({aid}): {exc}") from exc
        spec.keys = keys.strip()
    elif atype == "text":
        text = raw.get("text")
        if not isinstance(text, str) or text == "":
            raise ConfigError(f"{where} ({aid}): для type='text' нужно непустое поле 'text'")
        spec.text = text
    elif atype == "password":
        value = raw.get("value", raw.get("text", ""))
        if not isinstance(value, str):
            raise ConfigError(f"{where} ({aid}): поле 'value' должно быть строкой")
        spec.value = value
    elif atype == "command":
        command = raw.get("command")
        if not isinstance(command, str) or not command.strip():
            raise ConfigError(f"{where} ({aid}): для type='command' нужно поле 'command'")
        spec.command = command.strip()
    return spec


def _config_from_dict(data: dict[str, Any], cfg: Config) -> None:
    warnings: list[str] = []

    trigger_raw = data.get("trigger", DEFAULT_TRIGGER)
    if not isinstance(trigger_raw, str):
        raise ConfigError("Поле 'trigger' должно быть строкой")
    try:
        cfg.trigger = parse_trigger(trigger_raw)
    except KeySpecError as exc:
        raise ConfigError(f"Поле 'trigger': {exc}") from exc

    delay = data.get("execute_delay_ms", DEFAULT_EXECUTE_DELAY_MS)
    if isinstance(delay, bool) or not isinstance(delay, int):
        raise ConfigError("Поле 'execute_delay_ms' должно быть целым числом")
    if not 0 <= delay <= 3000:
        raise ConfigError("Поле 'execute_delay_ms' должно быть в диапазоне 0..3000")
    cfg.execute_delay_ms = delay

    appearance_raw = data.get("appearance", {})
    if not isinstance(appearance_raw, dict):
        raise ConfigError("Поле 'appearance' должно быть объектом")
    scale = appearance_raw.get("scale", DEFAULT_SCALE)
    if isinstance(scale, bool) or not isinstance(scale, (int, float)):
        raise ConfigError("Поле 'appearance.scale' должно быть числом")
    if not 0.5 <= float(scale) <= 2.0:
        raise ConfigError("Поле 'appearance.scale' должно быть в диапазоне 0.5..2.0")
    dim = appearance_raw.get("dim", DEFAULT_DIM)
    if isinstance(dim, bool) or not isinstance(dim, int):
        raise ConfigError("Поле 'appearance.dim' должно быть целым числом")
    if not 0 <= dim <= 220:
        raise ConfigError("Поле 'appearance.dim' должно быть в диапазоне 0..220")
    cfg.appearance = Appearance(scale=float(scale), dim=dim)

    actions_raw = data.get("actions")
    if not isinstance(actions_raw, list):
        raise ConfigError("Поле 'actions' должно быть массивом")
    if not 1 <= len(actions_raw) <= MAX_ACTIONS:
        raise ConfigError(
            f"В 'actions' должно быть от 1 до {MAX_ACTIONS} действий (сейчас {len(actions_raw)})"
        )
    seen: set[str] = set()
    cfg.actions = [_parse_action(a, i, seen) for i, a in enumerate(actions_raw)]

    known_top = {"version", "trigger", "execute_delay_ms", "appearance", "actions"}
    for key in data:
        if key not in known_top:
            warnings.append(f"Неизвестное поле конфига проигнорировано: {key!r}")
    if not any(a.type == "password" for a in cfg.actions):
        # Не предупреждение, просто нет действия-пароля — всё в порядке.
        pass
    cfg.warnings = warnings

