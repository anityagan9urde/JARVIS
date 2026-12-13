import unittest

from actions import Actions
from app.perception.gestures import Event


class FakeKeys:
    def __init__(self, pointer=(0, 0), monitor=(0, 0, 1920, 1080)):
        self._pointer, self._monitor, self.calls = pointer, monitor, []

    def press(self, *vks):
        self.calls.append(("press", vks))

    def pointer(self):
        return self._pointer

    def move_pointer(self, x, y):
        self.calls.append(("move", (x, y)))

    def click(self):
        self.calls.append(("click", ()))

    def monitor(self, x, y):
        return self._monitor


class ActionTests(unittest.TestCase):
    def test_media_keys(self):
        for kind, vk in (("next", 0xB0), ("previous", 0xB1), ("volume_up", 0xAF), ("volume_down", 0xAE)):
            keys = FakeKeys(); Actions(keys).handle(Event(kind, 0.0, {"began": 0.0}))
            self.assertEqual(keys.calls, [("press", (vk,))])

    def test_pointer_switch_and_cancel_restores_pointer(self):
        keys = FakeKeys(pointer=(100, 200), monitor=(0, 0, 1920, 1080)); a = Actions(keys)
        a.handle(Event("taskview_open", 0, {"began": 0}))
        a.handle(Event("point", 0.1, {"x": 0.5, "y": 0.5}))
        a.handle(Event("cancel", 0.2, {"began": 0}))
        self.assertEqual(keys.calls, [("press", (0x5B, 0x09)), ("move", (960, 540)), ("press", (0x1B,)), ("move", (100, 200))])

    def test_pointer_pick_clicks(self):
        keys = FakeKeys(); a = Actions(keys)
        a.handle(Event("taskview_open", 0, {"began": 0}))
        a.handle(Event("pick", 0.5, {"began": 0, "x": 0.25, "y": 0.5}))
        self.assertEqual(keys.calls[-2:], [("move", (480, 540)), ("click", ())])

    def test_second_monitor(self):
        keys = FakeKeys(pointer=(2500, 300), monitor=(1920, 0, 4480, 1440)); a = Actions(keys)
        a.handle(Event("taskview_open", 0, {"began": 0})); a.handle(Event("point", 0.1, {"x": 0.0, "y": 1.0}))
        self.assertEqual(keys.calls[-1], ("move", (1920, 1440)))

    def test_steps_pick_is_enter(self):
        keys = FakeKeys(); a = Actions(keys)
        a.handle(Event("step", 0, {"direction": "right", "began": 0})); a.handle(Event("pick", 0.1, {"began": 0}))
        self.assertEqual(keys.calls, [("press", (0x27,)), ("press", (0x0D,))])

    def test_steps_cancel_does_not_move_pointer(self):
        keys = FakeKeys(); a = Actions(keys)
        a.handle(Event("taskview_open", 0, {"began": 0})); a.handle(Event("cancel", 0.4, {"began": 0}))
        self.assertEqual(keys.calls, [("press", (0x5B, 0x09)), ("press", (0x1B,))])

    def test_arrows(self):
        for direction, vk in (("left", 0x25), ("up", 0x26), ("right", 0x27), ("down", 0x28)):
            keys = FakeKeys(); Actions(keys).handle(Event("step", 0, {"direction": direction, "began": 0}))
            self.assertEqual(keys.calls, [("press", (vk,))])

    def test_dry_run_touches_nothing(self):
        keys = FakeKeys(); said = Actions(keys, dry=True).handle(Event("next", 0, {"began": 0}))
        self.assertEqual(keys.calls, []); self.assertTrue(said)

    def test_unknown_event_does_nothing(self):
        keys = FakeKeys()
        self.assertIsNone(Actions(keys).handle(Event("wave", 0, {})))
        self.assertEqual(keys.calls, [])


if __name__ == "__main__":
    unittest.main()
