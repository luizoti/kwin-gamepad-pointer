import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from kwin_gamepad_pointer import notify as notify_mod


class TestNotifyModeStrings(unittest.TestCase):
    def test_pt_br_by_default(self):
        with mock.patch.dict(os.environ, {"LANG": "pt_BR.UTF-8", "LC_ALL": ""}, clear=False):
            self.assertEqual(notify_mod.mode_strings(True)[0], "Modo ponteiro: LIGADO")
            self.assertEqual(notify_mod.mode_strings(False)[0], "Modo ponteiro: DESLIGADO")

    def test_english_locale(self):
        with mock.patch.dict(os.environ, {"LANG": "en_US.UTF-8", "LC_ALL": ""}, clear=False):
            self.assertEqual(notify_mod.mode_strings(True)[0], "Pointer mode: ON")
            self.assertEqual(notify_mod.mode_strings(False)[0], "Pointer mode: OFF")


class TestNotifyBackends(unittest.TestCase):
    def test_disabled_by_env(self):
        with mock.patch.dict(os.environ, {notify_mod.ENV_DISABLE: "1"}):
            with mock.patch.object(notify_mod.shutil, "which", return_value="/bin/notify-send"):
                with mock.patch.object(notify_mod.subprocess, "run") as run:
                    self.assertFalse(notify_mod.notify_mode(True))
                    run.assert_not_called()

    def test_notify_send_is_preferred(self):
        with mock.patch.dict(os.environ, {"LANG": "pt_BR.UTF-8", "LC_ALL": ""}):
            with mock.patch.object(notify_mod.shutil, "which", return_value="/usr/bin/notify-send"):
                with mock.patch.object(notify_mod.subprocess, "run",
                                       return_value=mock.Mock(returncode=0)) as run:
                    self.assertTrue(notify_mod.notify_mode(False))
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[0], "notify-send")
        self.assertIn("DESLIGADO", " ".join(cmd))

    def test_kdialog_fallback_when_notify_send_fails(self):
        def which(cmd):
            return "/usr/bin/" + cmd if cmd in ("notify-send", "kdialog") else None

        results = [mock.Mock(returncode=1), mock.Mock(returncode=0)]
        with mock.patch.object(notify_mod.shutil, "which", side_effect=which):
            with mock.patch.object(notify_mod.subprocess, "run", side_effect=results) as run:
                self.assertTrue(notify_mod.notify("t", "b"))
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.args[0][0], "kdialog")

    def test_no_backend_returns_false_without_raising(self):
        with mock.patch.object(notify_mod.shutil, "which", return_value=None):
            with mock.patch.object(notify_mod.subprocess, "run") as run:
                self.assertFalse(notify_mod.notify("t", "b"))
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
