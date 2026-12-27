"""Installer: system dependencies + Python package + systemd user service.

Invoked three ways, all converging here:

* ``./install.sh`` from a source checkout (passes ``--source-dir``);
* ``kwin-gamepad-pointer install`` after ``pip install``/``pipx install``
  (the Python dependencies are already installed by pip in this case,
  so only the system packages, unit file and config are handled);
* ``python -m kwin_gamepad_pointer.install`` (same as install.sh).

System dependencies are installed with the detected package manager
(dnf/yum, apt-get, pacman, zypper or apk) through ``sudo`` -- the
``python3-evdev`` system package avoids compiling the ``evdev`` wheel.
``--no-system-deps`` skips that step (e.g. in CI).  ``--dry-run`` prints
every command without executing (or writing) anything.
"""

from __future__ import annotations

import argparse
import atexit
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from importlib import resources
from pathlib import Path

from .constants import APP, CONFIG_DIR, SERVICE_NAME
from .util import log

PACKAGE = "kwin-gamepad-pointer"

# Required packages are installed in one shot; optional ones are
# best-effort (their absence only disables an optional feature).
SYSTEM_PACKAGES: dict[str, dict[str, list[str]]] = {
    "dnf": {
        "required": ["python3", "python3-evdev", "systemd", "libnotify"],
        "optional": ["kf6-kconfig"],  # kwriteconfig6
    },
    "yum": {
        "required": ["python3", "python3-evdev", "systemd", "libnotify"],
        "optional": ["kf6-kconfig"],
    },
    "apt-get": {
        # python3-venv: Ubuntu splits ensurepip out of python3, without
        # it `python3 -m venv` fails.
        "required": ["python3", "python3-venv", "python3-evdev", "systemd", "libnotify-bin"],
        "optional": ["kwriteconfig6"],
    },
    "pacman": {
        "required": ["python", "python-evdev", "libnotify", "systemd"],
        "optional": ["kconfig"],  # kwriteconfig6
    },
    "zypper": {
        "required": ["python3", "python3-evdev", "libnotify-tools", "systemd"],
        "optional": ["kf6-kconfig", "python3-venv"],
    },
    "apk": {
        "required": ["python3", "py3-evdev", "libnotify"],
        "optional": [],
    },
}

MANAGER_PREFERENCE = ["dnf", "yum", "apt-get", "pacman", "zypper", "apk"]

_FALLBACK_UNIT = """\
[Unit]
Description=Modo ponteiro configuravel para controle (KDE/uinput)
After=graphical-session.target

[Service]
Type=simple
ExecStart=%h/.local/bin/gamepad-pointer-toggle --daemon
ExecReload=/bin/kill -HUP $MAINPID
Restart=on-failure
RestartSec=2
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=default.target
"""


# --------------------------------------------------------------------- utils

def _run(cmd: list[str], dry_run: bool = False) -> int:
    print("+ " + shlex.join(cmd), flush=True)
    if dry_run:
        return 0
    return subprocess.run(cmd, check=False).returncode


def _sudo_prefix() -> list[str] | None:
    if os.geteuid() == 0:
        return []
    if shutil.which("sudo"):
        return ["sudo"]
    return None


def _should_refuse_root(*, euid: int | None, dry_run: bool, allow_root: bool) -> bool:
    if dry_run or allow_root or euid is None:
        return False
    return euid == 0


def _refuse_root_if_needed(dry_run: bool) -> bool:
    """Refuse to install as root/sudo (except --dry-run / explicit override).

    Everything this installer sets up is per-user: ~/.config, ~/.local
    and the systemd *user* service. Running the whole script under sudo
    installs into /root and `systemctl --user` then fails because there
    is no user session bus for root. The script already uses sudo
    internally, only for the system packages.
    """
    allow = os.environ.get("KWIN_GAMEPAD_POINTER_ALLOW_ROOT", "").strip().lower() in (
        "1", "true", "yes",
    )
    euid = os.geteuid() if hasattr(os, "geteuid") else None
    if not _should_refuse_root(euid=euid, dry_run=dry_run, allow_root=allow):
        return False
    log("erro: nao rode com sudo/root (exemplo errado: sudo ./install.sh)")
    log("       Este instalador ja usa sudo apenas para os pacotes do sistema;")
    log("       o restante (venv, ~/.config, servico systemd de usuario) e do seu usuario.")
    log("       Com sudo tudo iria para /root e o `systemctl --user` falharia")
    log("       (sem $XDG_RUNTIME_DIR/$DBUS_SESSION_BUS_ADDRESS para o root).")
    log("       Rode novamente como usuario normal: ./install.sh")
    if os.environ.get("SUDO_USER"):
        log("       Artefatos de uma execucao anterior como root podem travar o pip; limpe com:")
        log("         sudo rm -rf src/*.egg-info build dist")
    log("       (override para containers/testes: KWIN_GAMEPAD_POINTER_ALLOW_ROOT=1)")
    return True


def _session_available(runtime_dir: str | None, uid: int | None, exists) -> bool:
    """True when a systemd user session (logind) seems reachable."""
    if runtime_dir:
        return exists(runtime_dir)
    return uid is not None and exists(f"/run/user/{uid}")


def _user_session_available() -> bool:
    euid = os.geteuid() if hasattr(os, "geteuid") else None
    return _session_available(
        os.environ.get("XDG_RUNTIME_DIR"), euid, lambda p: Path(p).is_dir()
    )


_BUILD_IGNORE = shutil.ignore_patterns(
    ".git", "graphify-out", "dist", "build", "__pycache__", "*.egg-info",
    ".venv", "venv", ".pytest_cache", ".ruff_cache", "*.pyc",
)


def _make_build_tree(source: Path, dry_run: bool) -> tuple[Path | None, Path]:
    """Copy the source tree to a temp dir for pip/pipx to build from.

    Building in place makes setuptools write ``src/*.egg-info`` into the
    checkout; if a previous run did that as root, pip as the normal user
    dies with "Cannot update time stamp of directory ...egg-info".
    Building from a clean copy avoids the problem entirely.
    Returns (temp_root_or_None, path_to_build).
    """
    if dry_run:
        return None, source
    tmp_root = Path(tempfile.mkdtemp(prefix="kwin-gamepad-pointer-build-"))
    dest = tmp_root / (source.name or "kwin-gamepad-pointer")
    shutil.copytree(source, dest, ignore=_BUILD_IGNORE)
    return tmp_root, dest


def detect_manager() -> str | None:
    for name in MANAGER_PREFERENCE:
        if shutil.which(name):
            return name
    return None


def system_install_commands(manager: str, packages: list[str]) -> list[list[str]]:
    """Pure command builder (unit-testable): install commands for a manager."""
    sudo = _sudo_prefix()
    if sudo is None or not packages:
        return []
    if manager in ("dnf", "yum"):
        return [sudo + [manager, "install", "-y", *packages]]
    if manager == "apt-get":
        return [
            sudo + ["apt-get", "update"],
            sudo + ["apt-get", "install", "-y", *packages],
        ]
    if manager == "pacman":
        return [sudo + ["pacman", "-Sy", "--noconfirm", *packages]]
    if manager == "zypper":
        return [sudo + ["zypper", "--non-interactive", "install", *packages]]
    if manager == "apk":
        return [sudo + ["apk", "add", *packages]]
    return []


def install_system_dependencies(dry_run: bool = False) -> bool:
    manager = detect_manager()
    if manager is None:
        log("aviso: nenhum gerenciador de pacotes reconhecido (dnf/apt/pacman/zypper/apk)")
        log("       instale manualmente: python3-evdev, systemd (busctl) e libnotify (notify-send)")
        return False
    if _sudo_prefix() is None and os.geteuid() != 0:
        log("aviso: sudo nao encontrado; pulando dependencias do sistema")
        log("       instale manualmente: " + " ".join(SYSTEM_PACKAGES[manager]["required"]))
        return False
    ok = True
    for group in ("required", "optional"):
        packages = SYSTEM_PACKAGES[manager][group]
        if not packages:
            continue
        for cmd in system_install_commands(manager, packages):
            if _run(cmd, dry_run=dry_run) != 0:
                if group == "required":
                    ok = False
                else:
                    log(f"aviso: pacotes opcionais nao instalados: {' '.join(packages)}")
    return ok


# ------------------------------------------------------------------- package

def _local_bin() -> Path:
    override = os.environ.get("XDG_BIN_HOME")
    if override:
        return Path(override)
    return Path.home() / ".local" / "bin"


def _venv_dir() -> Path:
    data_home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(data_home) / APP / "venv"


def _guess_binary(method: str) -> Path:
    if method == "venv":
        return _local_bin() / "gamepad-pointer-toggle"
    return _local_bin() / "gamepad-pointer-toggle"


def _python_with_evdev() -> Path | None:
    """First candidate interpreter that can already ``import evdev``.

    The system ``python3-evdev`` package (installed above) is far cheaper
    than compiling/flavouring an evdev wheel inside pipx, and not every
    platform ships evdev wheels for every CPython version.
    """
    candidates: list[Path] = []
    for cand in (sys.executable, shutil.which("python3"), "/usr/bin/python3", "/usr/local/bin/python3"):
        if cand:
            path = Path(cand)
            if path not in candidates:
                candidates.append(path)
    for path in candidates:
        if not path.is_file():
            continue
        try:
            rc = subprocess.run(
                [str(path), "-c", "import evdev"],
                capture_output=True, timeout=15, check=False,
            ).returncode
        except (OSError, subprocess.SubprocessError):
            continue
        if rc == 0:
            return path
    return None


def _choose_method(method: str, *, evdev_python: Path | None, has_pipx: bool) -> str:
    if method != "auto":
        return method
    if evdev_python is not None:
        return "venv"  # --system-site-packages reuses the system evdev
    return "pipx" if has_pipx else "venv"


def install_python_package(
    method: str = "auto",
    source_dir: str | None = None,
    dry_run: bool = False,
) -> Path | None:
    """Install the Python package (and its evdev dependency). Returns the binary path."""
    if source_dir is None:
        # Invoked from an already-installed console script: pip/pipx has
        # already installed every Python dependency.
        binary = shutil.which("gamepad-pointer-toggle") or shutil.which(APP)
        if binary:
            return Path(binary)
        log("aviso: pacote nao encontrado no PATH; rode: pipx install kwin-gamepad-pointer")
        return None

    source = Path(source_dir).expanduser().resolve()
    if not (source / "pyproject.toml").is_file():
        log(f"erro: pyproject.toml nao encontrado em {source}")
        return None

    tmp_root, source = _make_build_tree(source, dry_run)
    if tmp_root is not None:
        atexit.register(shutil.rmtree, tmp_root, ignore_errors=True)

    evdev_python = _python_with_evdev()
    chosen = _choose_method(method, evdev_python=evdev_python, has_pipx=bool(shutil.which("pipx")))
    if chosen == "venv" and evdev_python is not None:
        log(f"usando {evdev_python} (evdev do sistema disponivel) para criar o venv")

    if chosen == "pipx":
        if not shutil.which("pipx"):
            log("erro: pipx nao encontrado (use --method venv)")
            return None
        if _run(["pipx", "install", "--force", str(source)], dry_run=dry_run) != 0 and not dry_run:
            return None
        binary = shutil.which("gamepad-pointer-toggle")
        return Path(binary) if binary else Path.home() / ".local" / "bin" / "gamepad-pointer-toggle"

    if chosen == "venv":
        venv_dir = _venv_dir()
        venv_python = venv_dir / "bin" / "python"
        if not venv_python.is_file():
            base_python = str(evdev_python or sys.executable)
            if _run([base_python, "-m", "venv", "--system-site-packages", str(venv_dir)],
                    dry_run=dry_run) != 0 and not dry_run:
                return None
        pip = venv_dir / "bin" / "pip"
        if _run([str(pip), "install", str(source)], dry_run=dry_run) != 0 and not dry_run:
            return None
        # Expose the console scripts from ~/.local/bin (systemd-friendly stable path).
        if not dry_run:
            bin_dir = _local_bin()
            bin_dir.mkdir(parents=True, exist_ok=True)
            for name in ("gamepad-pointer-toggle", APP):
                link = bin_dir / name
                target = venv_dir / "bin" / name
                if link.is_symlink() or link.is_file():
                    link.unlink()
                elif link.exists():
                    log(f"aviso: {link} existe e nao sera substituido")
                    continue
                link.symlink_to(target)
        return _guess_binary("venv")

    if chosen == "pip-user":
        if _run([sys.executable, "-m", "pip", "install", "--user", str(source)],
                dry_run=dry_run) != 0 and not dry_run:
            return None
        binary = shutil.which("gamepad-pointer-toggle")
        return Path(binary) if binary else _guess_binary("pip-user")

    log(f"erro: metodo de instalacao desconhecido: {method}")
    return None


# --------------------------------------------------------------------- unit

def unit_dir() -> Path:
    config_home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(config_home) / "systemd" / "user"


def load_unit_template() -> str:
    try:
        return (
            resources.files(__package__)
            .joinpath("data", SERVICE_NAME)
            .read_text(encoding="utf-8")
        )
    except (FileNotFoundError, ModuleNotFoundError, TypeError):
        return _FALLBACK_UNIT


def render_unit(binary: Path, chord: str | None = None, include_virtual: bool = False) -> str:
    extras: list[str] = ["--daemon"]
    if chord:
        extras += ["--chord", chord]
    if include_virtual:
        extras += ["--include-virtual"]
    exec_start = " ".join([str(binary), *extras])
    lines = []
    for line in load_unit_template().splitlines():
        if line.startswith("ExecStart="):
            lines.append(f"ExecStart={exec_start}")
        else:
            lines.append(line)
    return "\n".join(lines) + "\n"


def write_unit(binary: Path, chord: str | None, include_virtual: bool, dry_run: bool = False) -> Path:
    path = unit_dir() / SERVICE_NAME
    text = render_unit(binary, chord=chord, include_virtual=include_virtual)
    print(f"unidade: {path}\n{text}", flush=True)
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return path


def _systemctl_user(*args: str, dry_run: bool = False) -> bool:
    if not shutil.which("systemctl"):
        log("aviso: systemctl nao encontrado; servico nao gerenciado")
        return False
    return _run(["systemctl", "--user", *args], dry_run=dry_run) == 0


# -------------------------------------------------------------------- flows

def do_install(args: argparse.Namespace) -> int:
    if _refuse_root_if_needed(args.dry_run):
        return 2
    if args.chord and not re.fullmatch(r"[A-Za-z0-9_+( )]+", args.chord):
        log(f"erro: --chord invalido: {args.chord!r}")
        return 2

    if not args.no_system_deps:
        install_system_dependencies(dry_run=args.dry_run)
    else:
        log("pulando dependencias do sistema (--no-system-deps)")

    binary = install_python_package(
        method=args.method, source_dir=args.source_dir, dry_run=args.dry_run
    )
    if binary is None and not args.dry_run:
        return 1
    binary = binary or _guess_binary(args.method if args.method != "auto" else "venv")

    write_unit(binary, chord=args.chord, include_virtual=args.include_virtual,
               dry_run=args.dry_run)

    if not args.dry_run:
        from .mapping import DEFAULT_MAPPING, ensure_default_mapping

        try:
            if ensure_default_mapping(DEFAULT_MAPPING):
                print(f"mapeamento padrao criado: {DEFAULT_MAPPING}")
        except OSError as exc:
            log(f"aviso: nao consegui criar o mapeamento padrao: {exc}")

    service_started = False
    if not args.no_service:
        if not args.dry_run and not _user_session_available():
            # No logind user session (root/sudo shell, container, SSH
            # without lingering): `systemctl --user` can only fail with
            # "$DBUS_SESSION_BUS_ADDRESS and $XDG_RUNTIME_DIR not
            # defined" -- say so once, clearly, instead of three times.
            log("aviso: sem sessao systemd de usuario detectada (sem $XDG_RUNTIME_DIR):")
            log("       o servico foi escrito mas NAO habilitado/iniciado ainda.")
            log(f"       Numa sessao grafica, SEM sudo, rode: systemctl --user enable --now {SERVICE_NAME}")
        else:
            _systemctl_user("daemon-reload", dry_run=args.dry_run)
            if not _systemctl_user("enable", SERVICE_NAME, dry_run=args.dry_run):
                log("aviso: nao consegui habilitar o servico (sem sessao systemd de usuario?)")
            service_started = _systemctl_user("restart", SERVICE_NAME, dry_run=args.dry_run) or args.dry_run
            if not service_started:
                log("aviso: nao consegui iniciar o servico; inicie com (sem sudo):")
                log(f"       systemctl --user enable --now {SERVICE_NAME}")
    else:
        log("pulando servico systemd (--no-service)")

    print()
    print("Instalado com sucesso.")
    print(f"  binario   : {binary}")
    print(f"  servico   : {unit_dir() / SERVICE_NAME}")
    print(f"  mapeamento: {CONFIG_DIR}/mapping.conf")
    if not args.no_service and not args.dry_run:
        print()
        if service_started:
            print("Teste: pressione o atalho no controle ou rode: gamepad-pointer-toggle --toggle")
        else:
            print(f"Habilite o servico (sem sudo): systemctl --user enable --now {SERVICE_NAME}")
    return 0


def do_uninstall(args: argparse.Namespace) -> int:
    if _refuse_root_if_needed(args.dry_run):
        return 2
    print("Removendo gamepad-pointer-toggle...")
    _systemctl_user("disable", "--now", SERVICE_NAME, dry_run=args.dry_run)

    unit = unit_dir() / SERVICE_NAME
    if args.dry_run:
        print(f"+ rm -f {unit}")
    elif unit.is_file():
        unit.unlink()

    venv_dir = _venv_dir()
    pipx_venv = Path.home() / ".local" / "share" / "pipx" / "venvs" / PACKAGE
    if args.dry_run:
        print(f"+ removeria {venv_dir} e/ou pipx uninstall {PACKAGE}")
    elif venv_dir.is_dir():
        shutil.rmtree(venv_dir, ignore_errors=True)
        for name in ("gamepad-pointer-toggle", APP):
            link = _local_bin() / name
            if link.is_symlink() and str(venv_dir) in os.readlink(link):
                link.unlink()
    elif pipx_venv.is_dir() and shutil.which("pipx"):
        _run(["pipx", "uninstall", PACKAGE])
    else:
        _run([sys.executable, "-m", "pip", "uninstall", "-y", PACKAGE])

    _systemctl_user("daemon-reload", dry_run=args.dry_run)

    if args.purge_config:
        if args.dry_run:
            print(f"+ rm -rf {CONFIG_DIR}")
        elif Path(CONFIG_DIR).is_dir():
            shutil.rmtree(CONFIG_DIR, ignore_errors=True)
    else:
        print(f"Mapeamento preservado em {CONFIG_DIR} (use --purge-config para remover).")
    print("Removido. O plugin do KWin nao foi alterado.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="kwin-gamepad-pointer install",
        description="Instala dependencias, o pacote e o servico systemd de usuario.",
    )
    ap.add_argument("--chord", default="", help="atalho no controle (padrao: BTN_MODE+BTN_START)")
    ap.add_argument("--include-virtual", action="store_true",
                    help="aceita tambem o controle virtual do Sunshine")
    verdict = ap.add_mutually_exclusive_group()
    verdict.add_argument("--uninstall", action="store_true", help="remove a instalacao")
    ap.add_argument("--purge-config", action="store_true",
                    help="com --uninstall: remove tambem ~/.config/kwin-gamepad-pointer")
    ap.add_argument("--no-system-deps", action="store_true",
                    help="nao instala dependencias do sistema (dnf/apt/pacman/...)")
    ap.add_argument("--no-service", action="store_true",
                    help="nao escreve/habilita o servico systemd de usuario")
    ap.add_argument("--method", choices=["auto", "pipx", "venv", "pip-user"], default="auto",
                    help="como instalar o pacote Python (padrao: auto = pipx ou venv)")
    ap.add_argument("--source-dir", default=None,
                    help=argparse.SUPPRESS)  # used by ./install.sh from a checkout
    ap.add_argument("--dry-run", action="store_true",
                    help="mostra os comandos sem executar nem escrever nada")
    ap.add_argument("-y", "--yes", action="store_true",
                    help="aceita a instalacao via gerenciador de pacotes (padrao)")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.uninstall:
        return do_uninstall(args)
    return do_install(args)


if __name__ == "__main__":
    raise SystemExit(main())
