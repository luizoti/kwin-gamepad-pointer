# kwin-gamepad-pointer

**Gamepad-as-mouse/keyboard mode for KDE Plasma (Wayland), with a fully
configurable mapping and an on-pad toggle chord.**

> 🇧🇷 Brazilian Portuguese version: [README.pt-BR.md](README.pt-BR.md)

It was built for the classic Sunshine streaming case where the sticks move
the cursor and the triggers click — over USB and Bluetooth, and even inside
the stream. The daemon reads the gamepad through `evdev`, injects
mouse/keyboard through `/dev/uinput` (works on Wayland), and turns KWin's
own `gamecontroller` plugin off at startup to avoid double mapping.

> Validated on Fedora 44 · KDE Plasma 6.7.5 (Wayland) · 8BitDo Ultimate 2 Wireless.

Turning the mode on or off — via the gamepad chord or via
`--on`/`--off`/`--toggle` — shows a desktop notification
(`Modo ponteiro: LIGADO/DESLIGADO`, or `Pointer mode: ON/OFF` on English
locales). Disable it with `notify = false` in `mapping.conf` or
`KWIN_GAMEPAD_POINTER_NO_NOTIFY=1`.

## How it works

1. The daemon reads the gamepad via `evdev`.
2. In pointer mode it injects mouse/keyboard via `/dev/uinput`.
3. Holding the **Guide + Start** chord for **2 s** toggles the mode.
4. The mapping lives in `~/.config/kwin-gamepad-pointer/mapping.conf` and
   can be reloaded without restarting
   (`systemctl --user reload gamepad-pointer-toggle`).
5. At startup the `gamecontroller` KWin plugin is unloaded over D-Bus
   (it was the thing turning any gamepad into a pointer).

## Installation

### From PyPI (recommended)

```bash
pipx install kwin-gamepad-pointer
kwin-gamepad-pointer install   # system deps + systemd user service + default mapping
```

`pipx` installs the Python package and its `evdev` dependency in an
isolated environment. The `install` command then:

- installs the system dependencies (`python3-evdev`, `busctl`/systemd,
  `notify-send`/libnotify) with your package manager (`dnf`, `apt`,
  `pacman`, `zypper`) via `sudo`;
- writes `~/.config/systemd/user/gamepad-pointer-toggle.service` pointing
  at the installed binary and enables it;
- creates the default mapping (never overwrites an existing one).

Plain `pip install kwin-gamepad-pointer` works too; run
`kwin-gamepad-pointer install` afterwards for the service setup.

### From a source checkout

```bash
git clone <this-repo> kwin-gamepad-pointer
cd kwin-gamepad-pointer
./install.sh
```

`install.sh` does everything above in one go (system packages first, then
the Python package via pipx or a venv under
`~/.local/share/kwin-gamepad-pointer/venv`).

### Options

```bash
./install.sh --help
./install.sh --chord BTN_THUMBL+BTN_THUMBR       # change the toggle chord
./install.sh --include-virtual                   # also accept Sunshine's virtual pad
./install.sh --method venv                       # force venv instead of pipx
./install.sh --no-system-deps                    # skip sudo/package-manager steps
./install.sh --no-service                        # package only, no systemd unit
./install.sh --dry-run                           # print commands, change nothing
./install.sh --uninstall                         # remove binary + service (keeps mapping)
./install.sh --uninstall --purge-config          # remove the mapping too
```

Requirements: read access to `/dev/input/eventX` (group `input` / logind
ACL `uaccess`) and write access to `/dev/uinput`. Notifications need
`notify-send` (falls back to `kdialog`/`zenity`).

## Usage

Both console scripts work; `gamepad-pointer-toggle` is the historical name
kept for the service and existing scripts:

```bash
gamepad-pointer-toggle --status    # mode, KWin plugin, mapping, chord
gamepad-pointer-toggle --on
gamepad-pointer-toggle --off
gamepad-pointer-toggle --toggle
gamepad-pointer-toggle --listen    # discover button names/codes
gamepad-pointer-toggle --init-config
kwin-gamepad-pointer install       # (re)install system deps + service
python -m kwin_gamepad_pointer --status
```

Default chord: **Guide + Start**. Chord buttons are **never** mapped, even
if they also appear in `[buttons]`. Every activation/deactivation shows a
desktop notification; `--on`/`--off` when already in that state still
notifies, and `--on`/`--off`/`--toggle` are immediate (they ignore `hold`).

## Mapping

File: `~/.config/kwin-gamepad-pointer/mapping.conf`.

```ini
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
# analog triggers: the harder you pull, the faster it scrolls
TRIGGER_LEFT = SCROLL_UP
TRIGGER_RIGHT = SCROLL_DOWN
DPAD_UP = KEY_UP
DPAD_DOWN = KEY_DOWN
DPAD_LEFT = KEY_LEFT
DPAD_RIGHT = KEY_RIGHT
BTN_SELECT = KEY_ESC
BTN_THUMBL = KEY_TAB
BTN_THUMBR = KEY_MENU
# 8BitDo Ultimate L4/R4 paddles
BTN_TRIGGER_HAPPY1 = KEY_VOLUMEDOWN
BTN_TRIGGER_HAPPY2 = KEY_VOLUMEUP
```

### Default layout (summary)

| Control | Function |
|---|---|
| Left stick | cursor |
| Right stick | scroll |
| Left/right trigger | analog scroll (up/down, proportional speed) |
| A / B | left / right click |
| Y / X | middle click / Enter |
| LB / RB | Backspace / Space |
| D-pad | arrow keys |
| Select | Esc |
| L3 / R3 | Tab / Menu |
| L4 / R4 | volume − / volume + |
| **Guide + Start (2 s)** | toggle pointer mode |

### Accepted actions

| Value | Effect |
|---|---|
| `MOUSE_LEFT` / `MOUSE_RIGHT` / `MOUSE_MIDDLE` | mouse click |
| `KEY_<NAME>` | Linux key (`KEY_ENTER`, `KEY_ESC`, `KEY_A`, `KEY_LEFTMETA`, …) |
| `SCROLL_UP` / `SCROLL_DOWN` / `SCROLL_LEFT` / `SCROLL_RIGHT` | continuous scroll while held |
| `NONE` | unmapped |

On **triggers** (`TRIGGER_LEFT/RIGHT`), `SCROLL_*` becomes **analog**
scroll: speed follows how far the trigger is pulled. On regular buttons it
scrolls at a fixed rate (`scroll_speed`) while held.

Button names are `evdev` codes (`BTN_SOUTH`, `BTN_EAST`, `BTN_TL`,
`BTN_THUMBL`, `BTN_TRIGGER_HAPPY1`, …). Use `--listen` to discover your
gamepad's exact names. Model-independent logical names:
`TRIGGER_LEFT/RIGHT` (analog triggers) and `DPAD_UP/DOWN/LEFT/RIGHT`
(D-pad hat).

### Sticks & other options

| Key | Values |
|---|---|
| `left` / `right` | `pointer` (move cursor), `scroll`, or `none` |
| `deadzone` | 0.0 – 0.9 |
| `sensitivity` | pixels/s at full deflection |
| `curve` | >1 is finer near the center |
| `scroll_speed` | "lines"/s at full deflection |

- `hold = 2`: seconds the chord must stay **continuously** pressed to
  toggle (`0` = immediate). Releasing early cancels.
- `grab = true`: grabs the gamepad exclusively in pointer mode (apps no
  longer receive its events). Default `false` keeps it visible to games.
- `notify = false`: disables the on/off desktop notification.
- `chord = BTN1+BTN2`: toggle chord; prefer buttons games don't use.
- `--chord` on the CLI (and in the systemd unit via the installer)
  overrides the chord from the mapping file.

Reload after editing:

```bash
systemctl --user reload gamepad-pointer-toggle
# or: kill -HUP <daemon pid>
```

An invalid mapping is rejected and the previous one stays active.

## Project structure

```
kwin-gamepad-pointer/
├── pyproject.toml                 # packaging metadata (PyPI-ready)
├── README.md / README.pt-BR.md
├── LICENSE / CHANGELOG.md
├── install.sh                     # thin bootstrap -> installer module
├── gamepad-pointer-toggle         # dev shim (source checkouts only)
├── src/kwin_gamepad_pointer/
│   ├── cli.py                     # --on/--off/--status/--listen/install…
│   ├── engine.py                  # evdev -> uinput engine + toggle chord
│   ├── mapping.py                 # mapping.conf parsing/default config
│   ├── notify.py                  # desktop notifications (notify-send/kdialog/zenity)
│   ├── kwin.py                    # KWin gamecontroller plugin on/off (D-Bus)
│   ├── devices.py                 # --listen interactive discovery
│   ├── state.py                   # pid/state files, signalling the daemon
│   ├── installer.py               # system deps + package + systemd service
│   ├── constants.py / util.py
│   └── data/                      # default mapping.conf + systemd unit
└── tests/
```

| Installed | Destination |
|---|---|
| console scripts | `~/.local/bin/{kwin-gamepad-pointer,gamepad-pointer-toggle}` (pipx/venv) |
| service | `~/.config/systemd/user/gamepad-pointer-toggle.service` |
| mapping | `~/.config/kwin-gamepad-pointer/mapping.conf` |
| state/pid | `$XDG_RUNTIME_DIR/kwin-gamepad-pointer.{state,pid}` |

## Diagnostics

```bash
systemctl --user status gamepad-pointer-toggle
journalctl --user -u gamepad-pointer-toggle -f
gamepad-pointer-toggle --status
gamepad-pointer-toggle --listen

# read-only: state of the old KWin plugin
busctl --user get-property org.kde.KWin /Plugins org.kde.KWin.Plugins LoadedPlugins
```

If the chord does not fire:

1. `journalctl` should show `monitorando: <gamepad> (/dev/input/eventX)`.
2. Confirm the chord buttons with `--listen`.
3. Check permissions on `/dev/input/eventX` and `/dev/uinput`, and that a
   notification backend works (`notify-send test`).

### Ubuntu / sudo pitfalls

- **Never run `./install.sh` with `sudo`** (or as root). The script
  already uses `sudo` internally, only for the system packages.
  Everything else — venv, `~/.config`, the systemd **user** service —
  belongs to your normal user. With sudo it all lands in `/root` and
  `systemctl --user` fails with `$DBUS_SESSION_BUS_ADDRESS and
  $XDG_RUNTIME_DIR not defined`. The installer now refuses to run as
  root and tells you this. (`KWIN_GAMEPAD_POINTER_ALLOW_ROOT=1`
  overrides, for containers/tests only.)
- Enable/start the service **without** sudo, from a graphical/logind
  session: `systemctl --user enable --now gamepad-pointer-toggle.service`
  — likewise, never `sudo systemctl --user …`.
- `Cannot update time stamp of directory 'src/kwin_gamepad_pointer.egg-info'`:
  a previous root/sudo run left root-owned build artifacts in the
  checkout. Remove them (`sudo rm -rf src/*.egg-info build dist`) and
  re-run `./install.sh` as your user. Current installers build from a
  clean temporary copy, so this only affects manual `pip install .`.
- Ubuntu splits `ensurepip` into `python3-venv`; the installer includes
  it in the `apt` dependencies (`python3 -m venv` fails without it).

## The original problem (background)

The symptom was the gamepad turning into a mouse under Sunshine, over USB
and Bluetooth alike. The culprit was KWin's `gamecontroller` plugin
(`kwinrc` → `[Plugins] gamecontrollerEnabled=true`), which converts any
gamepad into pointer/keyboard — including Sunshine's virtual pad injected
into the same session.

Writing `gamecontrollerEnabled=false` plus `org.kde.KWin.reconfigure` does
**not** unload an already-loaded plugin (hence the apparent need to log
out). Live switching is done over D-Bus:

```bash
busctl --user call org.kde.KWin /Plugins org.kde.KWin.Plugins UnloadPlugin s gamecontroller
busctl --user call org.kde.KWin /Plugins org.kde.KWin.Plugins LoadPlugin   s gamecontroller
```

The daemon does this at startup (ensuring it stays off) and no longer
depends on the plugin.

## Uninstall

```bash
kwin-gamepad-pointer uninstall        # or: ./install.sh --uninstall
pipx uninstall kwin-gamepad-pointer   # remove the pipx-managed package
```

The mapping in `~/.config/kwin-gamepad-pointer/` is preserved; add
`--purge-config` to remove it too.

## Notes

- `grab = false` keeps the gamepad visible to games; in pointer mode
  events reach the focused app **and** are converted. Use `grab = true`
  for exclusivity.
- Closing the daemon releases any grab and every pressed key/button.
- If **Steam** is open, Steam Input's *Desktop Layout* produces the same
  symptom (stick = cursor, triggers = click); disable it or close Steam.
- Without accessible `/dev/uinput` the daemon fails to start; fix
  permissions (group `input`, udev rule) or rely on logind/session ACLs.

## Development / publishing

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
python -m build && twine check dist/*
```

Releases are built and uploaded to PyPI by the tag-triggered GitHub
Actions workflow in `.github/workflows/publish.yml` (trusted publishing).
