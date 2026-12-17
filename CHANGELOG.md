# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.1]

Installer fixes reported on Ubuntu:

### Fixed

- Installing under `sudo`/root no longer silently installs into `/root`
  and then fails at `systemctl --user` (`$DBUS_SESSION_BUS_ADDRESS and
  $XDG_RUNTIME_DIR not defined`): the installer now refuses early with
  instructions (run without sudo; it elevates only for system packages).
  `KWIN_GAMEPAD_POINTER_ALLOW_ROOT=1` overrides for containers/tests.
- `systemctl --user` is only invoked when a logind user session is
  detected; otherwise one clear warning replaces three bus errors, with
  the exact `systemctl --user enable --now …` command to run later
  (without sudo).
- pip builds now run from a clean temporary copy of the source tree, so
  a root-owned `src/*.egg-info` left by a previous sudo run no longer
  breaks the install ("Cannot update time stamp of directory").
- apt dependencies now include `python3-venv` (Ubuntu splits `ensurepip`
  out of `python3`, without which `python3 -m venv` fails) and,
  optionally, `kwriteconfig6`.

## [1.0.0]

First packaged release. The single-file daemon from previous revisions
was modularized into an installable, publishable Python package
(`kwin-gamepad-pointer`, with the historical `gamepad-pointer-toggle`
console script kept for compatibility).

### Added

- Installable package (`pyproject.toml`, src layout, `evdev` dependency,
  console scripts `kwin-gamepad-pointer` / `gamepad-pointer-toggle`,
  `python -m kwin_gamepad_pointer`) ready to publish to PyPI.
- `kwin-gamepad-pointer install` / `uninstall` subcommands and a rewritten
  `install.sh` that installs the system dependencies (`python3-evdev`,
  `busctl`/systemd, `notify-send`/libnotify, optional `kwriteconfig6`)
  via dnf/apt/pacman/zypper/apk, installs the Python package with
  pipx/venv/`pip --user`, writes the systemd user unit and enables it.
- Desktop notification on every pointer-mode activation/deactivation
  (gamepad chord and `--on`/`--off`/`--toggle`, including the
  already-in-state CLI case), through `notify-send` with
  `kdialog`/`zenity` fallbacks; new `notify = false` mapping option and
  `KWIN_GAMEPAD_POINTER_NO_NOTIFY=1` environment switch. Notification
  text follows the desktop locale (EN/PT-BR).
- `--chord` CLI flag (also applied to the systemd unit by the installer;
  previously the installer wrote a flag the daemon did not accept).
- English README (`README.md`) alongside the Brazilian Portuguese one
  (`README.pt-BR.md`), MIT `LICENSE`, tests, and CI/release GitHub
  Actions workflows (PyPI trusted publishing on tags).

### Changed

- Monolith split into modules: `cli`, `engine`, `mapping`, `kwin`,
  `devices`, `state`, `notify`, `installer`, `constants`, `util`.
  Default mapping and systemd unit now live in package data
  (`src/kwin_gamepad_pointer/data/`).
- `--init-config`, `--status`, `--on/--off/--toggle` and the installer
  no longer require `python3-evdev` to be present (evdev is imported
  lazily, only for the daemon and `--listen`).

### Preserved behaviour

- Same `mapping.conf` format (plus the new `notify` key), same service
  name (`gamepad-pointer-toggle.service`), same state/pid files, same
  chord/hold semantics, same KWin `gamecontroller` handling.
