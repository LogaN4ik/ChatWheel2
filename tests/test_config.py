import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from chatwheel2.config import (
    DEFAULT_ACTIONS,
    MAX_ACTIONS,
    ActionSpec,
    Config,
    ConfigError,
    default_config,
    load_config,
)


def base_payload(**overrides):
    data = {
        "trigger": "rightctrl",
        "actions": [
            {"id": "copy", "label": "Копировать", "type": "hotkey", "keys": "ctrl+c"},
        ],
    }
    data.update(overrides)
    return data


class DefaultConfigTests(unittest.TestCase):
    def test_defaults(self):
        cfg = default_config()
        self.assertEqual(cfg.trigger, "rightctrl")
        self.assertEqual(len(cfg.actions), 8)
        self.assertEqual([a.id for a in cfg.actions], [d["id"] for d in DEFAULT_ACTIONS])
        types = {a.type for a in cfg.actions}
        self.assertEqual(types, {"hotkey", "password"})
        pwd = next(a for a in cfg.actions if a.type == "password")
        self.assertEqual(pwd.value, "")
        self.assertEqual(pwd.icon, "key")

    def test_roundtrip(self):
        cfg = default_config()
        restored = Config.from_dict(cfg.to_dict())
        self.assertEqual(restored.to_dict(), cfg.to_dict())
        self.assertEqual(restored.trigger, cfg.trigger)
        self.assertEqual(restored.execute_delay_ms, cfg.execute_delay_ms)
        self.assertEqual(restored.appearance, cfg.appearance)

    def test_default_icons(self):
        cfg = Config.from_dict(
            base_payload(
                actions=[
                    {"label": "A", "type": "hotkey", "keys": "ctrl+a"},
                    {"label": "B", "type": "text", "text": "hello"},
                    {"label": "C", "type": "password", "value": "x"},
                    {"label": "D", "type": "command", "command": "true"},
                ]
            )
        )
        self.assertEqual([a.icon for a in cfg.actions], ["bolt", "text", "key", "terminal"])


class LoadConfigTests(unittest.TestCase):
    def test_missing_file_created_with_defaults(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sub" / "config.json"
            cfg, returned = load_config(path)
            self.assertEqual(returned, path)
            self.assertTrue(path.exists())
            self.assertEqual(len(cfg.actions), 8)
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            # Повторная загрузка читает файл
            cfg2, _ = load_config(path)
            self.assertEqual(cfg2.to_dict(), cfg.to_dict())

    def test_save_is_atomic_and_private(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            cfg = default_config()
            cfg.save(path)
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["trigger"], "rightctrl")
            self.assertEqual([p.name for p in Path(td).iterdir()], ["config.json"])

    def test_full_custom_config(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            payload = base_payload(
                trigger="mouse_side",
                execute_delay_ms=50,
                appearance={"scale": 1.2, "dim": 0},
                actions=[
                    {"id": "pwd", "label": "Пароль", "type": "password", "value": "s3cret"},
                    {"id": "txt", "label": "Текст", "type": "text", "text": "Привет, мир!\nВторая строка"},
                    {"id": "cmd", "label": "Терминал", "type": "command", "command": "xterm"},
                    {"id": "hk", "label": "Отмена", "icon": "undo", "type": "hotkey", "keys": "Ctrl+Z"},
                ],
            )
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            cfg, _ = load_config(path)
            self.assertEqual(cfg.trigger, "mouse_side")
            self.assertEqual(cfg.execute_delay_ms, 50)
            self.assertEqual(cfg.appearance.scale, 1.2)
            self.assertEqual(cfg.appearance.dim, 0)
            self.assertEqual(len(cfg.actions), 4)
            self.assertEqual(cfg.actions[0].value, "s3cret")
            self.assertEqual(cfg.actions[1].text, "Привет, мир!\nВторая строка")
            self.assertEqual(cfg.actions[2].command, "xterm")
            self.assertEqual(cfg.actions[3].icon, "undo")
            self.assertEqual(cfg.actions[3].keys, "Ctrl+Z")

    def test_password_text_alias(self):
        cfg = Config.from_dict(
            base_payload(actions=[{"label": "P", "type": "password", "text": "abc"}])
        )
        self.assertEqual(cfg.actions[0].value, "abc")

    def test_unknown_top_level_field_warns(self):
        cfg = Config.from_dict(base_payload(something_else=123))
        self.assertEqual(len(cfg.warnings), 1)
        self.assertIn("something_else", cfg.warnings[0])

    def test_invalid_json_message(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            path.write_text("{ not json", encoding="utf-8")
            with self.assertRaises(ConfigError) as ctx:
                load_config(path)
            self.assertIn("JSON", str(ctx.exception))
            self.assertIn("строк", str(ctx.exception).lower())

    def test_non_object_root(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            path.write_text("[]", encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(path)

    def test_validation_errors(self):
        cases = [
            base_payload(trigger="ctrl+alt"),
            base_payload(trigger="nonsense"),
            base_payload(trigger=123),
            base_payload(execute_delay_ms=-1),
            base_payload(execute_delay_ms=3001),
            base_payload(execute_delay_ms="100"),
            base_payload(execute_delay_ms=True),
            base_payload(appearance={"scale": 0.1}),
            base_payload(appearance={"scale": 3}),
            base_payload(appearance={"scale": "big"}),
            base_payload(appearance={"dim": 221}),
            base_payload(appearance={"dim": -1}),
            base_payload(appearance=[]),
            base_payload(actions=[]),
            base_payload(actions="nope"),
            base_payload(actions=[{"label": "X", "type": "hotkey", "keys": "ctrl+c"}] * (MAX_ACTIONS + 1)),
            base_payload(actions=[{"label": "X", "type": "unknown"}]),
            base_payload(actions=[{"label": "", "type": "hotkey", "keys": "ctrl+c"}]),
            base_payload(actions=[{"label": "X", "type": "hotkey"}]),
            base_payload(actions=[{"label": "X", "type": "hotkey", "keys": "ctrl+"}]),
            base_payload(actions=[{"label": "X", "type": "hotkey", "keys": "ctrl+shift"}]),
            base_payload(actions=[{"label": "X", "type": "text"}]),
            base_payload(actions=[{"label": "X", "type": "text", "text": ""}]),
            base_payload(actions=[{"label": "X", "type": "password", "value": 5}]),
            base_payload(actions=[{"label": "X", "type": "command"}]),
            base_payload(actions=[{"label": "X", "type": "command", "command": "  "}]),
            base_payload(actions=["not an object"]),
            base_payload(
                actions=[
                    {"id": "dup", "label": "A", "type": "hotkey", "keys": "ctrl+a"},
                    {"id": "dup", "label": "B", "type": "hotkey", "keys": "ctrl+b"},
                ]
            ),
            base_payload(actions=[{"id": "  ", "label": "A", "type": "hotkey", "keys": "ctrl+a"}]),
            base_payload(actions=[{"label": "A", "type": "hotkey", "keys": "ctrl+a", "icon": ""}]),
        ]
        for i, payload in enumerate(cases):
            with self.subTest(i=i, payload=payload):
                with self.assertRaises(ConfigError):
                    Config.from_dict(payload)

    def test_generated_ids_when_missing(self):
        cfg = Config.from_dict(
            base_payload(
                actions=[
                    {"label": "A", "type": "hotkey", "keys": "ctrl+a"},
                    {"label": "B", "type": "text", "text": "b"},
                ]
            )
        )
        self.assertEqual([a.id for a in cfg.actions], ["action_1", "action_2"])


if __name__ == "__main__":
    unittest.main()
