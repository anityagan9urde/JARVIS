import unittest

import support  # noqa: F401
from app.perception.gesture_actions import (ESCAPE, MEDIA_PREV_TRACK, VOLUME_DOWN, VOLUME_UP, Actions,
                                            GestureListener)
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



def pressed(keys):
    return [vks for name, vks in keys.calls if name == "press"]


def gesture(kind, t=1.0, **detail):
    return {"kind": "gesture", "gesture": kind, "t": t, "detail": detail}


class MediaGateTests(unittest.TestCase):
    def test_swipe_is_ignored_when_nothing_plays(self):
        keys = FakeKeys()
        self.assertIsNone(Actions(keys, playing=lambda: False).handle(Event("next", 1.0)))
        self.assertEqual(pressed(keys), [])

    def test_swipe_acts_when_media_status_is_unknown(self):     # Review Focus 4
        keys = FakeKeys()
        Actions(keys, playing=lambda: None).handle(Event("previous", 1.0))
        self.assertEqual(pressed(keys), [(MEDIA_PREV_TRACK,)])

    def test_swipe_acts_while_something_plays(self):
        keys = FakeKeys()
        Actions(keys, playing=lambda: True).handle(Event("previous", 1.0))
        self.assertEqual(pressed(keys), [(MEDIA_PREV_TRACK,)])

    def test_volume_ignores_the_media_status(self):
        keys = FakeKeys()
        Actions(keys, playing=lambda: False).handle(Event("volume_up", 1.0))
        self.assertEqual(pressed(keys), [(VOLUME_UP,)])


class ListenerTests(unittest.TestCase):
    def test_listener_turns_gesture_events_into_keys(self):
        keys = FakeKeys()
        GestureListener(Actions(keys), enabled=lambda: True).on_perception("gesture", gesture("volume_down"))
        self.assertEqual(pressed(keys), [(VOLUME_DOWN,)])

    def test_listener_does_nothing_when_gestures_are_off(self):
        keys = FakeKeys()
        GestureListener(Actions(keys), enabled=lambda: False).on_perception("gesture", gesture("next"))
        self.assertEqual(pressed(keys), [])

    def test_process_ending_closes_an_open_taskview(self):       # Review Focus 1
        keys = FakeKeys()
        listener = GestureListener(Actions(keys), enabled=lambda: True)
        listener.on_perception("gesture", gesture("taskview_open"))
        listener.on_perception("stopped", {"kind": "stopped"})
        self.assertEqual(pressed(keys)[-1], (ESCAPE,))
        listener.on_perception("stopped", {"kind": "stopped"})       # only once
        self.assertEqual(pressed(keys).count((ESCAPE,)), 1)

    def test_pause_closes_an_open_taskview(self):
        keys = FakeKeys()
        listener = GestureListener(Actions(keys), enabled=lambda: True)
        listener.on_perception("gesture", gesture("taskview_open"))
        listener.on_perception("status", {"kind": "status", "camera": "paused"})
        self.assertEqual(pressed(keys)[-1], (ESCAPE,))

    def test_a_pick_closes_the_taskview_record(self):
        keys = FakeKeys()
        listener = GestureListener(Actions(keys), enabled=lambda: True)
        listener.on_perception("gesture", gesture("taskview_open"))
        listener.on_perception("gesture", gesture("pick"))
        listener.on_perception("stopped", {"kind": "stopped"})
        self.assertNotIn((ESCAPE,), pressed(keys))

    def test_a_cancel_closes_taskview_even_after_gestures_are_turned_off(self):   # review finding 2
        keys = FakeKeys()
        on = [True]
        listener = GestureListener(Actions(keys), enabled=lambda: on[0])
        listener.on_perception("gesture", gesture("taskview_open"))
        on[0] = False
        listener.on_perception("gesture", gesture("cancel"))
        self.assertEqual(pressed(keys)[-1], (ESCAPE,))
        listener.on_perception("gesture", gesture("cancel"))         # nothing open now: nothing sent
        self.assertEqual(pressed(keys).count((ESCAPE,)), 1)

    def test_a_cancel_with_nothing_open_and_gestures_off_sends_nothing(self):
        keys = FakeKeys()
        GestureListener(Actions(keys), enabled=lambda: False).on_perception("gesture", gesture("cancel"))
        self.assertEqual(pressed(keys), [])

    def test_other_events_are_ignored(self):
        keys = FakeKeys()
        GestureListener(Actions(keys), enabled=lambda: True).on_perception("mood", {"kind": "mood"})
        self.assertEqual(keys.calls, [])

    def test_a_failing_action_does_not_escape_the_listener(self):
        class Broken(FakeKeys):
            def press(self, *vks):
                raise OSError("SendInput failed")
        GestureListener(Actions(Broken()), enabled=lambda: True).on_perception("gesture", gesture("next"))


if __name__ == "__main__":
    unittest.main()
