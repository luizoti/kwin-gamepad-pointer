"""Daemon state (pid/state files) and CLI-to-daemon signalling."""

from __future__ import annotations

import os
import signal
import time

from .constants import PID_FILE, STATE_FILE


def daemon_pid() -> int | None:
    try:
        pid = int(open(PID_FILE, encoding="utf-8").read().strip())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def current_state() -> str | None:
    try:
        return open(STATE_FILE, encoding="utf-8").read().strip()
    except OSError:
        return None


def signal_toggle() -> bool:
    pid = daemon_pid()
    if pid is None:
        return False
    os.kill(pid, signal.SIGUSR1)
    return True


def wait_state(want: str, timeout: float = 1.5) -> str | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = current_state()
        if state == want:
            return state
        time.sleep(0.05)
    return current_state()
