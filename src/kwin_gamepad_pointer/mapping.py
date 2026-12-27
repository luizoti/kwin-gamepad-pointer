"""Mapping configuration: parsing, validation and the default config.

The evdev import is lazy so that ``--init-config``, ``--status``,
``--on/--off`` and the installer work on machines where
``python3-evdev`` is not (yet) installed -- e.g. while the installer is
still installing the system dependencies.
"""

from __future__ import annotations

import configparser
import os
from importlib import resources
from typing import Any

from .constants import DEFAULT_MAPPING
from .util import clamp, log

LOGICAL = {"TRIGGER_LEFT", "TRIGGER_RIGHT", "DPAD_UP", "DPAD_DOWN", "DPAD_LEFT", "DPAD_RIGHT"}

# Fallback used only if the packaged data file cannot be found (e.g. an
# incomplete build); the canonical default config lives in
# ``data/mapping.conf`` and is loaded below.
_FALLBACK_CONFIG = """\
[general]
chord = BTN_MODE+BTN_START
hold = 2
grab = false
notify = true

[sticks]
left = pointer
right = scroll
deadzone = 0.15
sensitivity = 1000
curve = 1.6
scroll_speed = 8

[buttons]
BTN_SOUTH = MOUSE_LEFT
BTN_EAST = MOUSE_RIGHT
BTN_NORTH = MOUSE_MIDDLE
BTN_WEST = KEY_ENTER
BTN_TL = KEY_BACKSPACE
BTN_TR = KEY_SPACE
TRIGGER_LEFT = SCROLL_UP
TRIGGER_RIGHT = SCROLL_DOWN
DPAD_UP = KEY_UP
DPAD_DOWN = KEY_DOWN
DPAD_LEFT = KEY_LEFT
DPAD_RIGHT = KEY_RIGHT
BTN_SELECT = KEY_ESC
BTN_THUMBL = KEY_TAB
BTN_THUMBR = KEY_MENU
BTN_TRIGGER_HAPPY1 = KEY_VOLUMEDOWN
BTN_TRIGGER_HAPPY2 = KEY_VOLUMEUP
"""


def _load_default_config() -> str:
    try:
        return (
            resources.files(__package__)
            .joinpath("data", "mapping.conf")
            .read_text(encoding="utf-8")
        )
    except (FileNotFoundError, ModuleNotFoundError, TypeError):
        return _FALLBACK_CONFIG


DEFAULT_CONFIG = _load_default_config()

_ecodes_cache: Any = None


def _ecodes() -> Any:
    """Return ``evdev.ecodes`` or raise an actionable error."""
    global _ecodes_cache
    if _ecodes_cache is None:
        try:
            from evdev import ecodes
        except ImportError as exc:
            raise RuntimeError(
                "python3-evdev nao encontrado "
                "(instale com: pip install kwin-gamepad-pointer "
                "ou sudo dnf install python3-evdev)"
            ) from exc
        _ecodes_cache = ecodes
    return _ecodes_cache


def parse_chord(spec: str) -> frozenset[int]:
    ecodes = _ecodes()
    codes = set()
    for name in spec.split("+"):
        name = name.strip().upper()
        code = getattr(ecodes, name, None)
        if not isinstance(code, int):
            raise ValueError(f"botao desconhecido no atalho: {name}")
        codes.add(code)
    if not codes:
        raise ValueError("atalho vazio")
    return frozenset(codes)


def parse_action(value: str):
    ecodes = _ecodes()
    v = value.strip().upper()
    if not v or v == "NONE":
        return None
    if v == "MOUSE_LEFT":
        return ("mouse", ecodes.BTN_LEFT)
    if v == "MOUSE_RIGHT":
        return ("mouse", ecodes.BTN_RIGHT)
    if v == "MOUSE_MIDDLE":
        return ("mouse", ecodes.BTN_MIDDLE)
    if v.startswith("KEY_"):
        code = getattr(ecodes, v, None)
        if isinstance(code, int):
            return ("key", code)
    scroll = {
        "SCROLL_UP": ("wheel", 1),
        "SCROLL_DOWN": ("wheel", -1),
        "SCROLL_LEFT": ("hwheel", -1),
        "SCROLL_RIGHT": ("hwheel", 1),
    }
    if v in scroll:
        return scroll[v]
    raise ValueError(f"acao desconhecida: {value!r}")


class Mapping:
    def __init__(self, path: str):
        self.path = path
        cp = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#",), strict=False)
        cp.optionxform = str
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        cp.read(path, encoding="utf-8")

        self.chord = parse_chord(cp.get("general", "chord", fallback="BTN_MODE+BTN_START"))
        self.hold = max(0.0, cp.getfloat("general", "hold", fallback=5.0))
        self.grab = cp.getboolean("general", "grab", fallback=False)
        self.notify_enabled = cp.getboolean("general", "notify", fallback=True)
        raw_skip = cp.get("general", "skip_dpad_apps", fallback="")
        self.skip_dpad_apps = {
            s.strip().lower() for s in raw_skip.replace(";", ",").split(",") if s.strip()
        }
        raw_inactive = cp.get("general", "inactive_while_apps", fallback="")
        self.inactive_while_apps = {
            s.strip().lower() for s in raw_inactive.replace(";", ",").split(",") if s.strip()
        }
        self.left_mode = cp.get("sticks", "left", fallback="pointer").strip().lower()
        self.right_mode = cp.get("sticks", "right", fallback="scroll").strip().lower()
        for name in ("left_mode", "right_mode"):
            if getattr(self, name) not in ("pointer", "scroll", "none"):
                raise ValueError(f"{name} invalido (use pointer|scroll|none)")
        self.deadzone = clamp(cp.getfloat("sticks", "deadzone", fallback=0.15), 0.0, 0.9)
        self.sensitivity = max(1.0, cp.getfloat("sticks", "sensitivity", fallback=1000.0))
        self.curve = max(0.1, cp.getfloat("sticks", "curve", fallback=1.6))
        self.scroll_speed = max(0.5, cp.getfloat("sticks", "scroll_speed", fallback=8.0))

        self.button_actions: dict[int, tuple] = {}
        self.logical_actions: dict[str, tuple] = {}
        if cp.has_section("buttons"):
            ecodes = _ecodes()
            for key, val in cp["buttons"].items():
                name = key.strip().upper()
                try:
                    action = parse_action(val)
                except ValueError as exc:
                    log(f"aviso: {exc} (ignorado)")
                    continue
                if name in LOGICAL:
                    self.logical_actions[name] = action
                else:
                    code = getattr(ecodes, name, None)
                    if not isinstance(code, int):
                        log(f"aviso: botao desconhecido ignorado: {name}")
                        continue
                    self.button_actions[code] = action


def ensure_default_mapping(path: str = DEFAULT_MAPPING) -> bool:
    """Create the default mapping file when missing. Returns True if created.

    For the default path the parent directory is created. For a custom
    path a missing file is an error, mirroring the original behaviour.
    """
    if os.path.isfile(path):
        return False
    if path != DEFAULT_MAPPING:
        raise FileNotFoundError(f"mapeamento nao encontrado: {path}")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(DEFAULT_CONFIG)
    log(f"mapeamento padrao criado: {path}")
    return True
