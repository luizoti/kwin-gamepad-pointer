import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from kwin_gamepad_pointer import __version__
from kwin_gamepad_pointer.installer import (
    SYSTEM_PACKAGES,
    _choose_method,
    render_unit,
    system_install_commands,
)

ROOT = Path(__file__).resolve().parents[1]


class TestSystemDependencyCommands(unittest.TestCase):
    def test_dnf_command(self):
        cmds = system_install_commands("dnf", SYSTEM_PACKAGES["dnf"]["required"])
        self.assertEqual(len(cmds), 1)
        self.assertIn("install", cmds[0])
        self.assertIn("-y", cmds[0])
        for pkg in SYSTEM_PACKAGES["dnf"]["required"]:
            self.assertIn(pkg, cmds[0])

    def test_apt_command_updates_first(self):
        cmds = system_install_commands("apt-get", SYSTEM_PACKAGES["apt-get"]["required"])
        self.assertIn("update", cmds[0])
        self.assertIn("libnotify-bin", cmds[1])

    def test_pacman_command_is_noninteractive(self):
        cmds = system_install_commands("pacman", SYSTEM_PACKAGES["pacman"]["required"])
        self.assertIn("--noconfirm", cmds[0])
        self.assertIn("python-evdev", cmds[0])

    def test_unknown_manager_yields_no_commands(self):
        self.assertEqual(system_install_commands("emerge", ["foo"]), [])


class TestChooseMethod(unittest.TestCase):
    def test_system_evdev_prefers_venv_over_pipx(self):
        self.assertEqual(
            _choose_method("auto", evdev_python=Path("/usr/bin/python3"), has_pipx=True),
            "venv",
        )

    def test_no_system_evdev_prefers_pipx(self):
        self.assertEqual(_choose_method("auto", evdev_python=None, has_pipx=True), "pipx")
        self.assertEqual(_choose_method("auto", evdev_python=None, has_pipx=False), "venv")

    def test_explicit_method_wins(self):
        self.assertEqual(
            _choose_method("pipx", evdev_python=Path("/usr/bin/python3"), has_pipx=False),
            "pipx",
        )


class TestRenderUnit(unittest.TestCase):
    def test_exec_start_replaced_with_extras(self):
        text = render_unit(
            Path("/home/user/.local/bin/gamepad-pointer-toggle"),
            chord="BTN_THUMBL+BTN_THUMBR",
            include_virtual=True,
        )
        self.assertIn(
            "ExecStart=/home/user/.local/bin/gamepad-pointer-toggle "
            "--chord BTN_THUMBL+BTN_THUMBR --include-virtual",
            text,
        )
        self.assertIn("WantedBy=default.target", text)


class TestPackagingMetadata(unittest.TestCase):
    def test_pyproject_declares_evdev_and_both_scripts(self):
        try:
            import tomllib
        except ModuleNotFoundError:
            self.skipTest("requires Python 3.11+ tomllib")
        data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        project = data["project"]
        self.assertEqual(project["name"], "kwin-gamepad-pointer")
        self.assertEqual(project["version"], __version__)
        self.assertTrue(any(d.startswith("evdev") for d in project["dependencies"]))
        self.assertEqual(
            set(project["scripts"]),
            {"kwin-gamepad-pointer", "gamepad-pointer-toggle"},
        )
        self.assertEqual(project["readme"], "README.md")

    def test_readmes_and_license_exist(self):
        for name in ("README.md", "README.pt-BR.md", "LICENSE", "CHANGELOG.md"):
            self.assertTrue((ROOT / name).is_file(), name)
        en = (ROOT / "README.md").read_text(encoding="utf-8")
        pt = (ROOT / "README.pt-BR.md").read_text(encoding="utf-8")
        self.assertIn("notification", en.lower())
        self.assertIn("notificação", pt.lower())


if __name__ == "__main__":
    unittest.main()
