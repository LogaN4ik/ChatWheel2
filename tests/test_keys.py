import unittest

from chatwheel2 import keys


class CanonicalKeyTests(unittest.TestCase):
    def test_modifier_aliases(self):
        self.assertEqual(keys.canonical_key("Ctrl"), "ctrl")
        self.assertEqual(keys.canonical_key("CONTROL"), "ctrl")
        self.assertEqual(keys.canonical_key("right ctrl"), "rightctrl")
        self.assertEqual(keys.canonical_key("KEY_RIGHTCTRL"), "rightctrl")
        self.assertEqual(keys.canonical_key("win"), "super")
        self.assertEqual(keys.canonical_key("AltGr"), "rightalt")

    def test_key_aliases(self):
        self.assertEqual(keys.canonical_key("Return"), "enter")
        self.assertEqual(keys.canonical_key("Esc"), "esc")
        self.assertEqual(keys.canonical_key("PgDn"), "pagedown")
        self.assertEqual(keys.canonical_key("A"), "a")
        self.assertEqual(keys.canonical_key("7"), "7")
        self.assertEqual(keys.canonical_key("F12"), "f12")
        self.assertEqual(keys.canonical_key("-"), "minus")
        self.assertEqual(keys.canonical_key("/"), "slash")

    def test_mouse_only_for_trigger(self):
        with self.assertRaises(keys.KeySpecError):
            keys.canonical_key("mouse_side")
        self.assertEqual(keys.canonical_key("mouse_side", allow_mouse=True), "mouse_side")
        self.assertEqual(keys.canonical_key("mouse4", allow_mouse=True), "mouse_side")
        self.assertEqual(keys.canonical_key("xbutton2", allow_mouse=True), "mouse_extra")

    def test_unknown_key(self):
        with self.assertRaises(keys.KeySpecError):
            keys.canonical_key("definitely_not_a_key")
        with self.assertRaises(keys.KeySpecError):
            keys.canonical_key("")
        with self.assertRaises(keys.KeySpecError):
            keys.canonical_key("f25")


class ComboTests(unittest.TestCase):
    def test_canonical_combos(self):
        self.assertEqual(keys.parse_combo("ctrl+c"), ("ctrl", "c"))
        self.assertEqual(keys.parse_combo("Ctrl + Shift + Z"), ("ctrl", "shift", "z"))
        self.assertEqual(keys.parse_combo("Ctrl+Shift+Z"), ("ctrl", "shift", "z"))
        self.assertEqual(keys.parse_combo("enter"), ("enter",))
        self.assertEqual(keys.parse_combo("alt+f4"), ("alt", "f4"))
        self.assertEqual(keys.parse_combo("rightctrl+shift+t"), ("rightctrl", "shift", "t"))

    def test_duplicate_modifiers_removed(self):
        self.assertEqual(keys.parse_combo("ctrl+ctrl+a"), ("ctrl", "a"))

    def test_invalid_combos(self):
        for bad in ["", "   ", "ctrl+", "+c", "ctrl+shift", "a+b", "c+ctrl", "ctrl+unknown", "ctrl++c"]:
            with self.subTest(bad=bad):
                with self.assertRaises(keys.KeySpecError):
                    keys.parse_combo(bad)

    def test_combo_label(self):
        self.assertEqual(keys.combo_label(keys.parse_combo("ctrl+shift+z")), "Ctrl+Shift+Z")


class TriggerTests(unittest.TestCase):
    def test_keyboard_triggers(self):
        self.assertEqual(keys.parse_trigger("RightCtrl"), "rightctrl")
        self.assertEqual(keys.parse_trigger("f12"), "f12")
        self.assertEqual(keys.parse_trigger("Key_RightCtrl"), "rightctrl")

    def test_mouse_triggers(self):
        self.assertEqual(keys.parse_trigger("mouse_side"), "mouse_side")
        self.assertEqual(keys.parse_trigger("Mouse4"), "mouse_side")
        self.assertEqual(keys.parse_trigger("mouse_middle"), "mouse_middle")

    def test_combo_rejected_as_trigger(self):
        with self.assertRaises(keys.KeySpecError):
            keys.parse_trigger("ctrl+alt")
        with self.assertRaises(keys.KeySpecError):
            keys.parse_trigger("")
        with self.assertRaises(keys.KeySpecError):
            keys.parse_trigger("unknown_key")

    def test_pretty_names(self):
        self.assertEqual(keys.pretty_name("rightctrl"), "Right Ctrl")
        self.assertEqual(keys.pretty_name("z"), "Z")
        self.assertEqual(keys.pretty_name("f5"), "F5")


class PlatformMapTests(unittest.TestCase):
    def test_windows_vk_covers_all(self):
        for token in keys.WINDOWS_VK:
            self.assertIsInstance(keys.windows_vk(token), int)
        self.assertEqual(keys.windows_vk("ctrl"), 0x11)
        self.assertEqual(keys.windows_vk("rightctrl"), 0xA3)
        self.assertEqual(keys.windows_vk("a"), 0x41)
        self.assertEqual(keys.windows_vk("enter"), 0x0D)
        self.assertEqual(keys.windows_vk("f12"), 0x7B)
        self.assertEqual(keys.windows_vk("pageup"), 0x21)

    def test_x11_names_covers_keys(self):
        canonical_keys = set(keys.KEY_ALIASES.values()) | set(keys.MODIFIER_ALIASES.values())
        canonical_keys |= {chr(c) for c in range(ord("a"), ord("z") + 1)}
        canonical_keys |= {str(d) for d in range(10)}
        canonical_keys |= {f"f{n}" for n in range(1, 25)}
        missing = [k for k in canonical_keys if k not in keys.XDOTOOL_NAMES]
        self.assertEqual(missing, [])
        self.assertEqual(
            keys.xdotool_names(("ctrl", "shift", "z")), ["ctrl", "shift", "z"]
        )
        self.assertEqual(keys.xdotool_names(("enter",)), ["Return"])

    def test_linux_codes(self):
        try:
            code = keys.linux_code("a")
        except RuntimeError:
            self.skipTest("evdev не установлен")
        self.assertEqual(keys.linux_code("ctrl"), 29)
        self.assertEqual(keys.linux_code("rightctrl"), 97)
        self.assertEqual(keys.linux_code("c"), 46)
        self.assertEqual(keys.linux_code("v"), 47)
        self.assertEqual(keys.linux_code("x"), 45)
        self.assertEqual(keys.linux_code("z"), 44)
        self.assertEqual(keys.linux_code("y"), 21)
        self.assertEqual(keys.linux_code("a"), 30)
        self.assertEqual(keys.linux_code("enter"), 28)
        self.assertEqual(keys.linux_code("mouse_side"), 275)
        self.assertEqual(code, 30)

    def test_linux_map_covers_keys(self):
        canonical_keys = set(keys.KEY_ALIASES.values()) | set(keys.MODIFIER_ALIASES.values())
        canonical_keys |= {chr(c) for c in range(ord("a"), ord("z") + 1)}
        canonical_keys |= {str(d) for d in range(10)}
        canonical_keys |= {f"f{n}" for n in range(1, 25)}
        missing = [k for k in canonical_keys if k not in keys.LINUX_EVDEV_NAMES]
        self.assertEqual(missing, [])
        for token in canonical_keys:
            try:
                keys.linux_code(token)
            except RuntimeError:
                self.skipTest("evdev не установлен")


if __name__ == "__main__":
    unittest.main()
