"""Shared constants and XDG paths."""

from __future__ import annotations

import os

APP = "kwin-gamepad-pointer"
CONFIG_DIR = os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), APP
)
DEFAULT_MAPPING = os.path.join(CONFIG_DIR, "mapping.conf")
RUNTIME_DIR = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
STATE_FILE = os.path.join(RUNTIME_DIR, f"{APP}.state")
PID_FILE = os.path.join(RUNTIME_DIR, f"{APP}.pid")

KWIN_DEST = "org.kde.KWin"
KWIN_PATH = "/Plugins"
KWIN_IFACE = "org.kde.KWin.Plugins"
KWIN_PLUGIN = "gamecontroller"
KWRITE = "kwriteconfig6"

MOUSE_NAME = "GP Pointer Mouse"
KEYBOARD_NAME = "GP Pointer Keyboard"
REPEAT_DELAY = 0.40
REPEAT_RATE = 1.0 / 30.0
TICK = 0.008  # ~125 Hz

SERVICE_NAME = "gamepad-pointer-toggle.service"
