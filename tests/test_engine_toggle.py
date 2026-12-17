import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    from evdev import ecodes

    from kwin_gamepad_pointer.engine import Engine

    HAVE_EVDEV = True
except Exception:  # noqa: BLE001
    HAVE_EVDEV = False


def _bare_engine(notify_enabled: bool = True) -> "Engine":
    """Engine instance without uinput/devices, enough for toggle logic."""
    eng = Engine.__new__(Engine)
    eng.mapping = SimpleNamespace(
        grab=False, notify_enabled=notify_enabled, logical_actions={}, path="x"
    )
    eng.active = False
    eng.devices = {}
    eng.pressed = set()
    eng.held_scroll = set()
    eng.trigger_on = {}
    eng.trigger_level = {}
    eng.trigger_axes = {}
    eng.axes = {}
    eng.hat = {ecodes.ABS_HAT0X: 0, ecodes.ABS_HAT0Y: 0}
    eng.acc = {ecodes.REL_X: 0.0, ecodes.REL_Y: 0.0}
    eng.acc_wheel = {ecodes.REL_WHEEL: 0.0, ecodes.REL_HWHEEL: 0.0}
    eng.last_tick = time.monotonic()
    eng.mouse = None
    eng.keyboard = None
    return eng


@unittest.skipUnless(HAVE_EVDEV, "requires python3-evdev")
class TestToggleNotifies(unittest.TestCase):
    def test_toggle_on_off_notifies_and_persists_state(self):
        from kwin_gamepad_pointer import engine as engine_mod

        eng = _bare_engine()
        with tempfile.TemporaryDirectory() as tmp:
            state = str(Path(tmp) / "state")
            with mock.patch.object(engine_mod, "STATE_FILE", state):
                with mock.patch.object(engine_mod, "notify_mode") as notify_mode:
                    self.assertTrue(eng.toggle())
                    self.assertEqual(Path(state).read_text(encoding="utf-8"), "on")
                    self.assertFalse(eng.toggle())
                    self.assertEqual(Path(state).read_text(encoding="utf-8"), "off")
            calls = [c.args[0] for c in notify_mode.call_args_list]
            self.assertEqual(calls, [True, False])

    def test_set_active_alone_does_not_notify(self):
        """Reload/shutdown use set_active(False): must stay silent."""
        from kwin_gamepad_pointer import engine as engine_mod

        eng = _bare_engine()
        eng.active = True
        with mock.patch.object(engine_mod, "notify_mode") as notify_mode:
            self.assertFalse(eng.set_active(False))
            notify_mode.assert_not_called()

    def test_toggle_respects_notify_disabled_in_mapping(self):
        from kwin_gamepad_pointer import engine as engine_mod

        eng = _bare_engine(notify_enabled=False)
        with tempfile.TemporaryDirectory() as tmp:
            state = str(Path(tmp) / "state")
            with mock.patch.object(engine_mod, "STATE_FILE", state):
                with mock.patch.object(engine_mod, "notify_mode") as notify_mode:
                    eng.toggle()
                    notify_mode.assert_not_called()


if __name__ == "__main__":
    unittest.main()
