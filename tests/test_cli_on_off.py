import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from kwin_gamepad_pointer import cli


def _args(**kw):
    base = dict(mapping="/nonexistent/mapping.conf", on=False, off=False, toggle=False)
    base.update(kw)
    return SimpleNamespace(**base)


class TestSetModeViaDaemon(unittest.TestCase):
    def _run(self, args, states, wait_result):
        with mock.patch.object(cli, "daemon_pid", return_value=4242):
            with mock.patch.object(cli, "current_state", side_effect=states):
                with mock.patch.object(cli, "signal_toggle") as signal_toggle:
                    with mock.patch.object(cli, "wait_state", return_value=wait_result):
                        with mock.patch.object(cli, "notify_mode") as notify_mode:
                            with mock.patch.object(cli, "print_status"):
                                cli._set_mode_via_daemon(args)
        return signal_toggle, notify_mode

    def test_on_when_already_on_notifies_without_signalling(self):
        signal_toggle, notify_mode = self._run(_args(on=True), ["on", "on"], "on")
        signal_toggle.assert_not_called()
        notify_mode.assert_called_once_with(True)

    def test_off_when_already_off_notifies_without_signalling(self):
        signal_toggle, notify_mode = self._run(_args(off=True), ["off", "off"], "off")
        signal_toggle.assert_not_called()
        notify_mode.assert_called_once_with(False)

    def test_on_from_off_signals_daemon_and_daemon_notifies(self):
        signal_toggle, notify_mode = self._run(_args(on=True), ["off", "off"], "on")
        signal_toggle.assert_called_once()
        notify_mode.assert_not_called()  # Engine.toggle() owns this notification

    def test_timeout_falls_back_to_notifying_actual_state(self):
        signal_toggle, notify_mode = self._run(_args(on=True), ["off", "off"], "off")
        signal_toggle.assert_called_once()
        notify_mode.assert_called_once_with(False)

    def test_daemon_stopped_exits(self):
        with mock.patch.object(cli, "daemon_pid", return_value=None):
            with self.assertRaises(SystemExit):
                cli._set_mode_via_daemon(_args(on=True))


if __name__ == "__main__":
    unittest.main()
