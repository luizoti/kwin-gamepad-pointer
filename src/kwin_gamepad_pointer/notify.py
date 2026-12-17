"""Desktop notifications for pointer-mode on/off.

Notification backends, in order:

1. ``notify-send`` (libnotify / org.freedesktop.Notifications) -- primary.
2. ``kdialog --passivepopup`` (KDE) -- fallback when libnotify is absent.
3. ``zenity --notification`` -- last resort.

Every backend failure is logged and swallowed: a missing notification
must never break toggling the pointer mode. Set the environment variable
``KWIN_GAMEPAD_POINTER_NO_NOTIFY=1`` (or ``notify = false`` in
``mapping.conf``) to disable notifications entirely.

Titles/bodies follow ``$LANG``/``$LC_ALL``: English locales get English
text, everything else keeps the original Brazilian Portuguese text.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys


def _warn(msg: str) -> None:
    # stderr (not log()): CLI --on/--off output stays parseable, while
    # under systemd journald captures both streams anyway.
    print(f"[gamepad-toggle] {msg}", file=sys.stderr, flush=True)

APP_NAME = "kwin-gamepad-pointer"
NOTIFY_APP_NAME = "Kwin Gamepad Pointer"
ENV_DISABLE = "KWIN_GAMEPAD_POINTER_NO_NOTIFY"


def _is_english() -> bool:
    lang = (os.environ.get("LC_ALL") or os.environ.get("LANG") or "").lower()
    return lang.startswith("en")


def mode_strings(enabled: bool) -> tuple[str, str]:
    """Return (title, body) for a pointer-mode state change."""
    if _is_english():
        if enabled:
            return (
                "Pointer mode: ON",
                "Sticks move/scroll; buttons follow mapping.conf",
            )
        return ("Pointer mode: OFF", "The gamepad is a gamepad again")
    if enabled:
        return (
            "Modo ponteiro: LIGADO",
            "Sticks movem/rolam; botoes conforme mapping.conf",
        )
    return ("Modo ponteiro: DESLIGADO", "O controle volta a ser so gamepad")


def notifications_enabled() -> bool:
    return os.environ.get(ENV_DISABLE, "").strip() not in ("1", "true", "yes")


def notify(title: str, body: str) -> bool:
    """Show a desktop notification. Returns True when a backend accepted it."""
    if not notifications_enabled():
        return False
    if shutil.which("notify-send"):
        result = subprocess.run(
            [
                "notify-send",
                "-a",
                NOTIFY_APP_NAME,
                "-i",
                "input-gaming",
                "--expire-time=3000",
                title,
                body,
            ],
            capture_output=True,
        )
        if result.returncode == 0:
            return True
        _warn("aviso: notify-send falhou; tentando outros backends")
    if shutil.which("kdialog"):
        result = subprocess.run(
            ["kdialog", "--title", NOTIFY_APP_NAME, "--passivepopup", f"{title}\n{body}", "3"],
            capture_output=True,
        )
        if result.returncode == 0:
            return True
    if shutil.which("zenity"):
        result = subprocess.run(
            ["zenity", "--notification", "--app-name=" + NOTIFY_APP_NAME, "--text", f"{title}: {body}"],
            capture_output=True,
        )
        if result.returncode == 0:
            return True
    _warn("aviso: nenhuma notificacao exibida (instale libnotify/notify-send)")
    return False


def notify_mode(enabled: bool) -> bool:
    """Notify that pointer mode was enabled/disabled. Returns success."""
    title, body = mode_strings(enabled)
    return notify(title, body)
