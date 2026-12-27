"""System tray icon for controlling the kwin-gamepad-pointer service.

Optional feature: requires PyQt6, PySide6 or PyQt5 (usually present on KDE).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from .constants import DEFAULT_MAPPING, SERVICE_NAME
from .state import current_state
from .version import __version__


def _load_qt():
    """Return (QtWidgets, QtGui, QtCore, qt6) or raise ImportError."""
    for name in ("PyQt6", "PySide6", "PyQt5"):
        try:
            if name == "PyQt6":
                from PyQt6 import QtCore, QtGui, QtWidgets  # type: ignore
                return QtWidgets, QtGui, QtCore, True
            if name == "PySide6":
                from PySide6 import QtCore, QtGui, QtWidgets  # type: ignore
                return QtWidgets, QtGui, QtCore, True
            from PyQt5 import QtCore, QtGui, QtWidgets  # type: ignore
            return QtWidgets, QtGui, QtCore, False
        except Exception:
            continue
    raise ImportError(
        "Tray requer PyQt6, PySide6 ou PyQt5. "
        "Instale com: sudo apt install python3-pyqt6 (ou python3-pyqt5)"
    )


def _session_env() -> dict[str, str]:
    """Env da sessão gráfica (útil quando o tray foi lançado fora da sessão)."""
    env = os.environ.copy()
    needed = {
        "DBUS_SESSION_BUS_ADDRESS",
        "XDG_CURRENT_DESKTOP",
        "XDG_SESSION_DESKTOP",
        "KDE_FULL_SESSION",
        "KDE_SESSION_VERSION",
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XDG_RUNTIME_DIR",
    }
    if not needed.issubset(env.keys()):
        try:
            r = subprocess.run(
                ["systemctl", "--user", "show-environment"],
                capture_output=True,
                text=True,
                check=False,
            )
            if r.returncode == 0:
                for line in r.stdout.splitlines():
                    if "=" in line:
                        k, v = line.split("=", 1)
                        if k in needed and not env.get(k):
                            env[k] = v
        except Exception:
            pass
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{os.getuid()}/bus")
    return env


def _run(cmd: list[str]) -> None:
    try:
        subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=_session_env(),
        )
    except OSError as exc:
        print(f"erro ao executar {' '.join(cmd)}: {exc}", file=sys.stderr)


def _notify(text: str) -> None:
    # Best-effort desktop notification; never fail the tray action.
    if shutil.which("notify-send"):
        _run(["notify-send", "-a", "kwin-gamepad-pointer", "kwin-gamepad-pointer", text])


def _open_cmd(path: str) -> list[str]:
    for cmd in (["xdg-open"], ["kde-open5"], ["kde-open"], ["gio", "open"], ["kioclient5", "exec"], ["kioclient", "exec"]):
        if shutil.which(cmd[0]):
            return [*cmd, path]
    return ["xdg-open", path]


def _open_config() -> None:
    path = DEFAULT_MAPPING
    if not os.path.isfile(path):
        try:
            from .mapping import ensure_default_mapping
            ensure_default_mapping(path)
        except Exception:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if not os.path.exists(path):
                open(path, "a", encoding="utf-8").close()
    _run(_open_cmd(path))


def _restart_service() -> None:
    try:
        r = subprocess.run(
            ["systemctl", "--user", "restart", SERVICE_NAME],
            capture_output=True,
            text=True,
            check=False,
            env=_session_env(),
        )
    except OSError as exc:
        _notify(f"Falha ao reiniciar serviço: {exc}")
        return
    if r.returncode == 0:
        _notify("Serviço reiniciado.")
    else:
        err = (r.stderr or r.stdout or "").strip() or f"código {r.returncode}"
        _notify(f"Falha ao reiniciar serviço: {err}")


def _is_active() -> bool:
    return current_state() == "on"


def _status_icon(color: str, base_icon, QtGui, QtCore, QtWidgets=None):
    size = 64
    pix = QtGui.QPixmap(size, size)
    pix.fill(QtCore.Qt.GlobalColor.transparent if hasattr(QtCore.Qt, "GlobalColor") else QtCore.Qt.transparent)
    painter = QtGui.QPainter(pix)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing if hasattr(QtGui.QPainter, "RenderHint") else QtGui.QPainter.Antialiasing)

    # Círculo de fundo (indica estado)
    painter.setBrush(QtGui.QColor(color))
    painter.setPen(QtCore.Qt.PenStyle.NoPen if hasattr(QtCore.Qt, "PenStyle") else QtCore.Qt.NoPen)
    margin = 4
    painter.drawEllipse(margin, margin, size - 2 * margin, size - 2 * margin)

    # Ícone do joystick por cima (tintado de branco para contraste)
    inner = size - 22
    icon_pix = base_icon.pixmap(inner, inner)
    if not icon_pix.isNull():
        tinted = QtGui.QPixmap(icon_pix.size())
        tinted.fill(QtCore.Qt.GlobalColor.transparent if hasattr(QtCore.Qt, "GlobalColor") else QtCore.Qt.transparent)
        tp = QtGui.QPainter(tinted)
        tp.drawPixmap(0, 0, icon_pix)
        tp.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceIn if hasattr(QtGui.QPainter, "CompositionMode") else QtGui.QPainter.CompositionMode_SourceIn)
        tp.fillRect(tinted.rect(), QtGui.QColor("white"))
        tp.end()
        x = (size - inner) // 2
        y = (size - inner) // 2
        painter.drawPixmap(x, y, tinted)

    painter.end()
    return QtGui.QIcon(pix)


def run_tray() -> int:
    QtWidgets, QtGui, QtCore, is_qt6 = _load_qt()

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("kwin-gamepad-pointer")

    base_icon = QtGui.QIcon.fromTheme("input-gaming")
    if base_icon.isNull():
        base_icon = QtGui.QIcon.fromTheme("input-gamepad")
    if base_icon.isNull():
        base_icon = QtGui.QIcon.fromTheme("applications-games")
    if base_icon.isNull():
        base_icon = app.style().standardIcon(QtWidgets.QStyle.StandardPixmap.SP_ComputerIcon)

    active_icon = _status_icon("#2ecc71", base_icon, QtGui, QtCore)   # verde = ativo
    inactive_icon = _status_icon("#e74c3c", base_icon, QtGui, QtCore) # vermelho = inativo

    tray = QtWidgets.QSystemTrayIcon(inactive_icon)
    tray.setToolTip(f"kwin-gamepad-pointer v{__version__}")

    menu = QtWidgets.QMenu()

    # QAction location differs between Qt5 (QtWidgets) and Qt6 (QtGui).
    action_cls = QtGui.QAction if is_qt6 else QtWidgets.QAction

    version_action = action_cls(f"Versão: v{__version__}", menu)
    version_action.setEnabled(False)
    menu.addAction(version_action)

    menu.addSeparator()

    restart_action = action_cls("Reiniciar serviço", menu)
    restart_action.triggered.connect(_restart_service)
    menu.addAction(restart_action)

    config_action = action_cls("Abrir configuração", menu)
    config_action.triggered.connect(_open_config)
    menu.addAction(config_action)

    menu.addSeparator()

    quit_action = action_cls("Sair", menu)
    quit_action.triggered.connect(app.quit)
    menu.addAction(quit_action)

    tray.setContextMenu(menu)

    def refresh() -> None:
        active = _is_active()
        tray.setIcon(active_icon if active else inactive_icon)
        status = "ativo" if active else "inativo"
        tray.setToolTip(f"kwin-gamepad-pointer v{__version__} — {status}")

    timer = QtCore.QTimer()
    timer.setInterval(1000)
    timer.timeout.connect(refresh)
    timer.start()
    refresh()

    tray.show()

    if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
        print("aviso: bandeja do sistema indisponível neste ambiente.", file=sys.stderr)

    if is_qt6:
        return int(app.exec())
    return int(app.exec_())
