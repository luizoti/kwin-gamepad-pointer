"""KWin ``gamecontroller`` plugin handling (D-Bus via ``busctl``)."""

from __future__ import annotations

import re
import subprocess

from .constants import KWIN_DEST, KWIN_IFACE, KWIN_PATH, KWIN_PLUGIN, KWRITE
from .util import log


def _run(cmd: list[str], timeout: float = 2.0) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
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


def active_window_classes() -> set[str]:
    """Return lowercase identifiers for the active KWin window (best-effort)."""
    classes: set[str] = set()

    # qdbus6/qdbus (formato simples "key: value")
    for cmd in (["qdbus6", KWIN_DEST, KWIN_PATH, f"{KWIN_IFACE}.queryWindowInfo"],
                ["qdbus", KWIN_DEST, KWIN_PATH, f"{KWIN_IFACE}.queryWindowInfo"]):
        r = _run(cmd)
        if r and r.returncode == 0 and r.stdout:
            for line in r.stdout.lower().splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    if k.strip() in ("resourceclass", "resourcename", "desktopfile"):
                        v = v.strip()
                        if v:
                            classes.add(v)
            if classes:
                return classes

    # busctl (formato D-Bus estruturado)
    r = _run(["busctl", "--user", "call", KWIN_DEST, KWIN_PATH, KWIN_IFACE, "queryWindowInfo"])
    if r and r.returncode == 0 and r.stdout:
        out = r.stdout.lower()
        for key in ("resourceclass", "resourcename", "desktopfile"):
            m = re.search(r'"' + key + r'"\s+s\s+"([^"]*)"', out)
            if m and m.group(1):
                classes.add(m.group(1))
    return classes
