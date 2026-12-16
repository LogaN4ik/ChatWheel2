import unittest

from chatwheel2.actions import ActionError, ActionExecutor
from chatwheel2.backends.base import InjectorError
from chatwheel2.config import ActionSpec


class FakeInjector:
    name = "fake"

    def __init__(self, fail: str | None = None):
        self.calls = []
        self.closed = False
        self.fail = fail

    def type_text(self, text, *, sensitive=False):
        if self.fail:
            raise InjectorError(self.fail)
        self.calls.append(("type", text, sensitive))

    def send_hotkey(self, tokens):
        if self.fail:
            raise InjectorError(self.fail)
        self.calls.append(("hotkey", tuple(tokens)))

    def close(self):
        self.closed = True


def act(**kw):
    base = {"id": "x", "label": "Действие", "icon": "dot", "type": "hotkey"}
    base.update(kw)
    return ActionSpec(**base)


class ActionExecutorTests(unittest.TestCase):
    def setUp(self):
        self.injector = FakeInjector()
        self.commands = []
        self.executor = ActionExecutor(self.injector, self.commands.append)

    def test_hotkey(self):
        self.executor.execute(act(type="hotkey", keys="Ctrl+Shift+Z"))
        self.assertEqual(self.injector.calls, [("hotkey", ("ctrl", "shift", "z"))])

    def test_single_key_hotkey(self):
        self.executor.execute(act(type="hotkey", keys="enter"))
        self.assertEqual(self.injector.calls, [("hotkey", ("enter",))])

    def test_text(self):
        self.executor.execute(act(type="text", text="Привет, мир!"))
        self.assertEqual(self.injector.calls, [("type", "Привет, мир!", False)])

    def test_password(self):
        self.executor.execute(act(type="password", value="s3cret!"))
        self.assertEqual(self.injector.calls, [("type", "s3cret!", True)])

    def test_password_falls_back_to_text_field(self):
        self.executor.execute(act(type="password", value=None, text="abc"))
        self.assertEqual(self.injector.calls, [("type", "abc", True)])

    def test_empty_password_raises_helpful_error(self):
        with self.assertRaises(ActionError) as ctx:
            self.executor.execute(act(type="password", value=""))
        self.assertIn("пароль не задан", str(ctx.exception).lower())
        self.assertIn("config.json", str(ctx.exception))
        self.assertEqual(self.injector.calls, [])

    def test_empty_text_raises(self):
        with self.assertRaises(ActionError):
            self.executor.execute(act(type="text", text=""))
        with self.assertRaises(ActionError):
            self.executor.execute(act(type="text", text=None))

    def test_command(self):
        self.executor.execute(act(type="command", command="echo hi"))
        self.assertEqual(self.commands, ["echo hi"])

    def test_command_runner_error_passthrough(self):
        def runner(cmd):
            raise ActionError("Не удалось запустить команду: boom")

        ex = ActionExecutor(self.injector, runner)
        with self.assertRaises(ActionError) as ctx:
            ex.execute(act(type="command", command="x"))
        self.assertIn("boom", str(ctx.exception))

    def test_injector_error_wrapped_with_label(self):
        ex = ActionExecutor(FakeInjector(fail="нет связи с ydotoold"))
        with self.assertRaises(ActionError) as ctx:
            ex.execute(act(label="Копировать", type="hotkey", keys="ctrl+c"))
        self.assertIn("Копировать", str(ctx.exception))
        self.assertIn("ydotoold", str(ctx.exception))

    def test_bad_keys_wrapped(self):
        with self.assertRaises(ActionError) as ctx:
            self.executor.execute(act(type="hotkey", keys="ctrl+"))
        self.assertIn("не выполнено", str(ctx.exception))

    def test_unknown_type(self):
        with self.assertRaises(ActionError):
            self.executor.execute(act(type="magic"))


if __name__ == "__main__":
    unittest.main()
