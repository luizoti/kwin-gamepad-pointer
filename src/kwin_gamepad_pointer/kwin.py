"""KWin ``gamecontroller`` plugin handling (D-Bus via ``busctl``)."""

from __future__ import annotations

import subprocess

from .constants import KWIN_DEST, KWIN_IFACE, KWIN_PATH, KWIN_PLUGIN, KWRITE
from .util import log


def _run(cmd: list[str]) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True)
    except OSError:
        return None


def kwin_loaded() -> bool:
    r = _run(["busctl", "--user", "get-property", KWIN_DEST, KWIN_PATH, KWIN_IFACE, "LoadedPlugins"])
    return bool(r and f'"{KWIN_PLUGIN}"' in r.stdout)


def kwin_set(enable: bool) -> None:
    if kwin_loaded() == enable:
        return
    _run([KWRITE, "--file", "kwinrc", "--group", "Plugins",
          "--key", f"{KWIN_PLUGIN}Enabled", "true" if enable else "false"])
    method = "LoadPlugin" if enable else "UnloadPlugin"
    _run(["busctl", "--user", "call", KWIN_DEST, KWIN_PATH, KWIN_IFACE, method, "s", KWIN_PLUGIN])


def ensure_kwin_plugin_off() -> None:
    try:
        if kwin_loaded():
            kwin_set(False)
            log("plugin gamecontroller do KWin desligado (evita mapeamento duplo)")
    except Exception as exc:  # noqa: BLE001
        log(f"aviso: nao consegui checar o plugin do KWin: {exc}")
