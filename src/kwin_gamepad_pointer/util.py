"""Small shared helpers (logging, clamping, atomic file writes)."""

from __future__ import annotations

import os


def log(msg: str) -> None:
    print(f"[gamepad-toggle] {msg}", flush=True)


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def write_file(path: str, text: str) -> None:
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def key_name(code: int) -> str:
    """Human-readable evdev key name for a code (requires python3-evdev)."""
    from evdev import ecodes

    name = ecodes.bytype[ecodes.EV_KEY].get(code, code)
    if isinstance(name, (list, tuple)):
        name = name[0]
    return str(name)
