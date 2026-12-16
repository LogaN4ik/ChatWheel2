import math
import unittest

from chatwheel2.backends.linux_trigger import EV_KEY, TriggerState, _is_virtual_device


class TriggerStateTests(unittest.TestCase):
    def setUp(self):
        self.state = TriggerState(97)  # KEY_RIGHTCTRL

    def test_press_repeat_release(self):
        self.assertEqual(self.state.feed("dev1", EV_KEY, 97, 1), "press")
        self.assertTrue(self.state.is_down)
        self.assertIsNone(self.state.feed("dev1", EV_KEY, 97, 2))  # autorepeat
        self.assertIsNone(self.state.feed("dev1", EV_KEY, 97, 1))  # повторное нажатие
        self.assertEqual(self.state.feed("dev1", EV_KEY, 97, 0), "release")
        self.assertFalse(self.state.is_down)
        self.assertIsNone(self.state.feed("dev1", EV_KEY, 97, 0))

    def test_ignores_other_keys_and_event_types(self):
        self.assertIsNone(self.state.feed("dev1", EV_KEY, 30, 1))
        self.assertIsNone(self.state.feed("dev1", 2, 97, 1))  # EV_REL
        self.assertFalse(self.state.is_down)

    def test_two_devices_deduplicate(self):
        self.assertEqual(self.state.feed("dev1", EV_KEY, 97, 1), "press")
        self.assertIsNone(self.state.feed("dev2", EV_KEY, 97, 1))
        self.assertIsNone(self.state.feed("dev1", EV_KEY, 97, 0))
        self.assertTrue(self.state.is_down)
        self.assertEqual(self.state.feed("dev2", EV_KEY, 97, 0), "release")
        self.assertFalse(self.state.is_down)

    def test_forget_pressed_device_releases(self):
        self.state.feed("dev1", EV_KEY, 97, 1)
        self.state.feed("dev2", EV_KEY, 97, 1)
        self.assertIsNone(self.state.forget_device("dev1"))
        self.assertEqual(self.state.forget_device("dev2"), "release")
        self.assertIsNone(self.state.forget_device("unknown"))

    def test_reset(self):
        self.state.feed("dev1", EV_KEY, 97, 1)
        self.state.reset()
        self.assertFalse(self.state.is_down)
        self.assertEqual(self.state.feed("dev1", EV_KEY, 97, 1), "press")

    def test_virtual_device_filter(self):
        self.assertTrue(_is_virtual_device("ydotoold virtual device"))
        self.assertTrue(_is_virtual_device("ChatWheel2 test"))
        self.assertFalse(_is_virtual_device("AT Translated Set 2 keyboard"))
        self.assertFalse(_is_virtual_device("ELECOM TrackBall Mouse"))


class GeometrySanityTests(unittest.TestCase):
    def test_no_duplicate_sector_centers(self):
        from chatwheel2.wheel import sector_for_point

        for n in (2, 3, 4, 8, 12, 16):
            step = 360.0 / n
            for i in range(n):
                rad = math.radians(-90.0 + i * step)
                self.assertEqual(sector_for_point(100 * math.cos(rad), 100 * math.sin(rad), n, 20), i)


if __name__ == "__main__":
    unittest.main()
