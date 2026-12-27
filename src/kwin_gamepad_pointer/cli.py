"""Command-line interface for kwin-gamepad-pointer.

Entry points (both run :func:`main`):

* ``gamepad-pointer-toggle`` -- historical name (service, scripts, docs);
* ``kwin-gamepad-pointer`` -- canonical package name.

Sub-commands ``install``/``uninstall`` are delegated to
:mod:`kwin_gamepad_pointer.installer` before evdev is ever imported, so
installing works before ``python3-evdev`` exists on the machine.
"""

from __future__ import annotations

import argparse
import os
import sys

from .constants import DEFAULT_MAPPING
from .kwin import kwin_loaded
from .notify import notify_mode
from .state import current_state, daemon_pid, signal_toggle, wait_state
from .util import log


def _evdev_error() -> str:
    return (
        "python3-evdev nao encontrado "
        "(instale com: pip install kwin-gamepad-pointer "
        "ou sudo dnf install python3-evdev)"
    )


def print_status(mapping_path: str) -> None:
    pid = daemon_pid()
    state = current_state() if pid else None
    if pid:
        print(f"modo ponteiro: {'LIGADO' if state == 'on' else 'DESLIGADO'} (daemon pid {pid})")
    else:
        print("modo ponteiro: daemon parado")
    print(f"plugin KWin  : {'ligado' if kwin_loaded() else 'desligado'}")
    print(f"mapeamento   : {mapping_path}")
    try:
        from .mapping import Mapping
        from .util import key_name

        mapping = Mapping(mapping_path)
        enabled_desc = " (notificacoes desligadas)" if not mapping.notify_enabled else ""
        hold = f" (segurar {mapping.hold:.1f}s)" if mapping.hold > 0 else " (imediato)"
        print("atalho       : " + "+".join(sorted(key_name(c) for c in mapping.chord)) + hold + enabled_desc)
    except Exception as exc:  # noqa: BLE001
        print(f"atalho       : (erro no mapeamento: {exc})")


def _requested_state(args) -> str:
    """Desired state string for --on/--off/--toggle."""
    state = current_state()
    if args.toggle:
        return "off" if state == "on" else "on"
    return "on" if args.on else "off"


def _notify_enabled_for(mapping_path: str) -> bool:
    """Read the ``notify`` flag from the mapping file (default: enabled)."""
    try:
        from .mapping import Mapping

        return Mapping(mapping_path).notify_enabled
    except Exception:  # noqa: BLE001 - missing/invalid mapping: keep default
        return True


def _set_mode_via_daemon(args) -> None:
    """Handle --on/--off/--toggle, guaranteeing a notification either way.

    On an actual state change the daemon emits the notification from
    :meth:`Engine.toggle`.  When the mode is already in the desired
    state the daemon is not signalled, so the CLI notifies directly --
    otherwise ``--on`` on an already-on mode would stay silent.  If the
    daemon does not reach the desired state in time, the CLI notifies
    the *actual* resulting state as a fallback.
    """
    if daemon_pid() is None:
        sys.exit("daemon nao esta rodando (systemctl --user start gamepad-pointer-toggle)")

    notify_enabled = _notify_enabled_for(args.mapping)

    def show(state_str: str | None) -> None:
        if notify_enabled and state_str in ("on", "off"):
            notify_mode(state_str == "on")

    want = _requested_state(args)
    if current_state() == want and not args.toggle:
        show(want)
        print_status(args.mapping)
        return

    signal_toggle()
    final = wait_state(want)
    if final != want:
        log("aviso: o daemon nao confirmou o novo modo; notificando o estado atual")
        show(final)
    print_status(args.mapping)


def _dispatch_installer(argv: list[str]) -> int:
    from .installer import main as installer_main

    if argv and argv[0] == "uninstall":
        return installer_main(["--uninstall", *argv[1:]])
    if argv and argv[0] == "install":
        return installer_main(argv[1:])
    # "--install"/"--uninstall" flag form: the remaining argv belongs
    # to the installer.
    rest = [a for a in argv if a not in ("--install", "--uninstall")]
    if "--uninstall" in argv:
        rest = ["--uninstall", *rest]
    return installer_main(rest)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    if argv and (
        argv[0] in ("install", "uninstall") or "--install" in argv or "--uninstall" in argv
    ):
        return _dispatch_installer(argv)

    from .version import __version__

    ap = argparse.ArgumentParser(description="Modo ponteiro configuravel para controle (KDE/uinput)")
    ap.add_argument("--mapping", default=DEFAULT_MAPPING, help="arquivo de mapeamento")
    ap.add_argument("--chord", default=None,
                    help="sobrescreve o atalho do mapeamento (ex.: BTN_MODE+BTN_START)")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--on", action="store_true")
    ap.add_argument("--off", action="store_true")
    ap.add_argument("--toggle", action="store_true")
    ap.add_argument("--init-config", action="store_true")
    ap.add_argument("--listen", action="store_true")
    ap.add_argument("--include-virtual", action="store_true",
                    help="tambem reage ao controle virtual do Sunshine")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--install", action="store_true",
                    help="instala dependencias, pacote e servico systemd (ver: install --help)")
    ap.add_argument("--version", action="store_true", help="mostra a versao e sai")
    ap.add_argument("--tray", action="store_true",
                    help="abre o icone de bandeja (tray) para controlar o servico (padrao)")
    ap.add_argument("--daemon", action="store_true",
                    help="executa o daemon do mapeamento (usado pelo servico systemd)")
    args = ap.parse_args(argv)

    if args.version:
        print(f"kwin-gamepad-pointer {__version__}")
        return 0

    # Tray é o modo padrão quando nenhum modo explicito foi pedido.
    explicit_mode = any((
        args.status, args.on, args.off, args.toggle,
        args.init_config, args.listen, args.daemon,
    ))
    if args.tray or not explicit_mode:
        from .tray import run_tray
        return run_tray()

    if args.init_config:
        from .mapping import DEFAULT_CONFIG

        if os.path.isfile(args.mapping):
            print(f"ja existe: {args.mapping}")
        else:
            os.makedirs(os.path.dirname(args.mapping) or ".", exist_ok=True)
            with open(args.mapping, "w", encoding="utf-8") as fh:
                fh.write(DEFAULT_CONFIG)
            print(f"criado: {args.mapping}")
        return 0

    if args.status:
        print_status(args.mapping)
        return 0

    if args.listen:
        try:
            from .devices import listen
        except ImportError:
            sys.exit(_evdev_error())
        listen(args.include_virtual)
        return 0

    if args.on or args.off or args.toggle:
        _set_mode_via_daemon(args)
        return 0

    try:
        from .devices import listen  # noqa: F401  (ensures evdev is importable)
        from .engine import Engine
        from .mapping import Mapping, ensure_default_mapping, parse_chord
    except ImportError:
        sys.exit(_evdev_error())

    try:
        ensure_default_mapping(args.mapping)
    except FileNotFoundError as exc:
        sys.exit(str(exc))
    mapping = Mapping(args.mapping)
    if args.chord:
        mapping.chord = parse_chord(args.chord)
    Engine(mapping, include_virtual=args.include_virtual, debug=args.debug).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
