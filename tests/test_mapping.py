import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    import evdev  # noqa: F401
    from evdev import ecodes

    HAVE_EVDEV = True
except ImportError:
    HAVE_EVDEV = False

from kwin_gamepad_pointer.mapping import (
    DEFAULT_CONFIG,
    Mapping,
    ensure_default_mapping,
    parse_action,
    parse_chord,
)


@unittest.skipUnless(HAVE_EVDEV, "requires python3-evdev")
class TestParseHelpers(unittest.TestCase):
    def test_parse_chord(self):
        self.assertEqual(
            parse_chord("BTN_MODE+BTN_START"),
            frozenset({ecodes.BTN_MODE, ecodes.BTN_START}),
        )

    def test_parse_chord_unknown_button(self):
        with self.assertRaises(ValueError):
            parse_chord("BTN_NOPE")

    def test_parse_action_mouse_key_scroll_none(self):
        self.assertEqual(parse_action("MOUSE_LEFT"), ("mouse", ecodes.BTN_LEFT))
        self.assertEqual(parse_action("KEY_ENTER"), ("key", ecodes.KEY_ENTER))
        self.assertEqual(parse_action("SCROLL_UP"), ("wheel", 1))
        self.assertEqual(parse_action("SCROLL_LEFT"), ("hwheel", -1))
        self.assertIsNone(parse_action("NONE"))
        self.assertIsNone(parse_action(""))

    def test_parse_action_unknown(self):
        with self.assertRaises(ValueError):
            parse_action("FLY_TO_MOON")


@unittest.skipUnless(HAVE_EVDEV, "requires python3-evdev")
class TestMapping(unittest.TestCase):
    def _write(self, text: str) -> str:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False, encoding="utf-8")
        tmp.write(text)
        tmp.close()
        self.addCleanup(Path(tmp.name).unlink, missing_ok=True)
        return tmp.name

    def test_notify_defaults_on_and_can_be_disabled(self):
        on = Mapping(self._write(DEFAULT_CONFIG))
        self.assertTrue(on.notify_enabled)
        off = Mapping(self._write(DEFAULT_CONFIG.replace("notify = true", "notify = false")))
        self.assertFalse(off.notify_enabled)

    def test_default_config_shape(self):
        self.assertIn("chord = BTN_MODE+BTN_START", DEFAULT_CONFIG)
        self.assertIn("notify = true", DEFAULT_CONFIG)
        self.assertIn("TRIGGER_LEFT = SCROLL_UP", DEFAULT_CONFIG)

    def test_ensure_default_mapping_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "mapping.conf")
            # Non-default path must exist first (mirrors original behaviour).
            Path(path).write_text("# mine\n", encoding="utf-8")
            self.assertFalse(ensure_default_mapping(path))
            self.assertEqual(Path(path).read_text(encoding="utf-8"), "# mine\n")


if __name__ == "__main__":
    unittest.main()
