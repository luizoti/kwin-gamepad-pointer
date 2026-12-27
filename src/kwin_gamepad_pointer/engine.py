"""The pointer-mode engine: evdev in, uinput mouse/keyboard out."""

from __future__ import annotations

import math
import os
import select
import signal
import subprocess
import time

try:
    import evdev
    from evdev import UInput, ecodes
except ImportError as exc:  # pragma: no cover - exercised via CLI message
    raise RuntimeError(
        "python3-evdev nao encontrado "
        "(instale com: pip install kwin-gamepad-pointer "
        "ou sudo dnf install python3-evdev)"
    ) from exc

from .constants import (
    KEYBOARD_NAME,
    MOUSE_NAME,
    PID_FILE,
    REPEAT_DELAY,
    REPEAT_RATE,
    RUNTIME_DIR,
    STATE_FILE,
    TICK,
)
from .kwin import active_window_classes, ensure_kwin_plugin_off
from .mapping import Mapping
from .notify import notify_mode
from .util import clamp, key_name, log, write_file

__all__ = ["Engine", "is_gamepad", "is_virtual"]

# D-pad pode chegar como eixo HAT (ABS_HAT0*) ou como botoes (BTN_DPAD_*),
# dependendo do controle/driver. Unificamos ambos no mapeamento logico DPAD_*.
DPAD_KEY_TO_LOGICAL = {
    ecodes.BTN_DPAD_UP: "DPAD_UP",
    ecodes.BTN_DPAD_DOWN: "DPAD_DOWN",
    ecodes.BTN_DPAD_LEFT: "DPAD_LEFT",
    ecodes.BTN_DPAD_RIGHT: "DPAD_RIGHT",
}


def is_gamepad(dev: evdev.InputDevice) -> bool:
    caps = dev.capabilities(absinfo=False)
    keys = set(caps.get(ecodes.EV_KEY, []))
    axes = set(caps.get(ecodes.EV_ABS, []))
    return ecodes.BTN_SOUTH in keys and ecodes.ABS_X in axes and ecodes.ABS_Y in axes


def is_virtual(dev: evdev.InputDevice) -> bool:
    name = (dev.name or "").lower()
    return "libvirtualhid" in name or "sunshine" in name or name.startswith("gp pointer")


class Engine:
    def __init__(self, mapping: Mapping, include_virtual: bool = False, debug: bool = False):
        self.mapping = mapping
        self.include_virtual = include_virtual
        self.debug = debug
        self.active = False
        self.running = True
        self.pending_toggle = False
        self.pending_reload = False

        self.devices: dict[str, evdev.InputDevice] = {}
        self.ignored_paths: set[str] = set()
        self.last_scan = 0.0

        self.axes: dict[int, tuple[int, evdev.AbsInfo]] = {}
        self.trigger_axes: dict[str, int] = {}
        self.trigger_on: dict[str, bool] = {}
        self.hat = {ecodes.ABS_HAT0X: 0, ecodes.ABS_HAT0Y: 0}
        # Rastreia estado do D-pad por fonte (hat/key) para evitar duplicacao
        # quando o controle emite tanto ABS_HAT quanto BTN_DPAD_*.
        self.dpad_source_active: dict[str, set[str]] = {}
        self._skip_dpad_cache_until = 0.0
        self._skip_dpad_cached = False
        self._blocked_apps_cache_until = 0.0
        self._blocked_apps_cached = False
        self._auto_inactive_for_app = False

        self.pressed: set[tuple] = set()
        self.held_scroll: set[tuple] = set()
        self.trigger_level: dict[str, float] = {}
        self.held_keys: dict[int, list[float]] = {}
        self.acc = {ecodes.REL_X: 0.0, ecodes.REL_Y: 0.0}
        self.acc_wheel = {ecodes.REL_WHEEL: 0.0, ecodes.REL_HWHEEL: 0.0}
        self.last_tick = time.monotonic()

        self.chord_pressed: set[int] = set()
        self.chord_since: float | None = None
        self.chord_fired = False

        self.mouse: evdev.UInput | None = None
        self.keyboard: evdev.UInput | None = None
        self.build_uinput()

    # ---------------------------------------------------------------- uinput
    def build_uinput(self) -> None:
        keys = {
            a[1]
            for a in list(self.mapping.button_actions.values()) + list(self.mapping.logical_actions.values())
            if a and a[0] == "key"
        }
        keys |= {
            ecodes.KEY_UP, ecodes.KEY_DOWN, ecodes.KEY_LEFT, ecodes.KEY_RIGHT,
            ecodes.KEY_ENTER, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE, ecodes.KEY_TAB,
            ecodes.KEY_SPACE, ecodes.KEY_LEFTMETA, ecodes.KEY_PAGEUP, ecodes.KEY_PAGEDOWN,
            ecodes.KEY_MENU, ecodes.KEY_COMPOSE,
        }
        mouse_caps = {
            ecodes.EV_KEY: [ecodes.BTN_LEFT, ecodes.BTN_RIGHT, ecodes.BTN_MIDDLE],
            ecodes.EV_REL: [ecodes.REL_X, ecodes.REL_Y, ecodes.REL_WHEEL, ecodes.REL_HWHEEL],
        }
        keyboard_caps = {ecodes.EV_KEY: sorted(k for k in keys if isinstance(k, int) and k > 0)}
        self.mouse = UInput(mouse_caps, name=MOUSE_NAME, vendor=0x1234, product=0x0001, version=1)
        self.keyboard = UInput(keyboard_caps, name=KEYBOARD_NAME, vendor=0x1234, product=0x0002, version=1)
        log(f"dispositivos virtuais criados: {MOUSE_NAME} / {KEYBOARD_NAME}")

    def close_uinput(self) -> None:
        for dev in (self.mouse, self.keyboard):
            if dev is not None:
                try:
                    dev.close()
                except OSError:
                    pass
        self.mouse = self.keyboard = None

    # ------------------------------------------------------------ dispositivos
    def bind_layout(self, dev: evdev.InputDevice) -> None:
        caps = set(dev.capabilities(absinfo=False).get(ecodes.EV_ABS, []))
        if ecodes.ABS_Z in caps and ecodes.ABS_RZ in caps:
            self.trigger_axes = {"TRIGGER_LEFT": ecodes.ABS_Z, "TRIGGER_RIGHT": ecodes.ABS_RZ}
        elif ecodes.ABS_GAS in caps and ecodes.ABS_BRAKE in caps:
            self.trigger_axes = {"TRIGGER_LEFT": ecodes.ABS_BRAKE, "TRIGGER_RIGHT": ecodes.ABS_GAS}
        else:
            self.trigger_axes = {}

    def _same_physical_device(self, dev: evdev.InputDevice) -> str | None:
        """Return the path of an already-monitored device that is the same physical one."""
        phys = (getattr(dev, "phys", "") or "").strip()
        uniq = (getattr(dev, "uniq", "") or "").strip()
        if not phys and not uniq:
            return None
        for path, other in self.devices.items():
            other_phys = (getattr(other, "phys", "") or "").strip()
            other_uniq = (getattr(other, "uniq", "") or "").strip()
            if phys and other_phys == phys:
                # Mesmo endereco fisico; uniq (quando presente) deve coincidir.
                if not uniq or not other_uniq or other_uniq == uniq:
                    return path
            elif not phys and uniq and other_uniq == uniq:
                return path
        return None

    def refresh_devices(self) -> None:
        now = time.monotonic()
        if now - self.last_scan < 1.0:
            return
        self.last_scan = now

        present = set(evdev.list_devices())
        # Esqueca ignorados que sumiram (permite reconectar/reaparecer).
        self.ignored_paths &= present

        for path in present - set(self.devices) - self.ignored_paths:
            try:
                dev = evdev.InputDevice(path)
            except OSError:
                continue
            if not is_gamepad(dev) or (not self.include_virtual and is_virtual(dev)):
                dev.close()
                continue
            dup = self._same_physical_device(dev)
            if dup is not None:
                log(f"ignorando dispositivo duplicado: {dev.name} ({path}) [mesmo controle que {dup}]")
                self.ignored_paths.add(path)
                dev.close()
                continue
            self.devices[path] = dev
            log(f"monitorando: {dev.name} ({path})")
            if not self.trigger_axes:
                self.bind_layout(dev)

        for path in list(self.devices):
            if path not in present:
                self.drop_device(path)

    def drop_device(self, path: str) -> None:
        dev = self.devices.pop(path, None)
        if dev is not None:
            try:
                dev.close()
            except OSError:
                pass
            log(f"dispositivo removido: {path}")
        if self.active:
            self.release_all()
        self.chord_pressed.clear()
        self.chord_since = None
        self.chord_fired = False
        self.trigger_on.clear()
        self.trigger_level.clear()
        self.axes.clear()
        if hasattr(self, "dpad_source_active"):
            self.dpad_source_active.clear()
        else:
            self.dpad_source_active = {}
        self.hat = {ecodes.ABS_HAT0X: 0, ecodes.ABS_HAT0Y: 0}

    # --------------------------------------------------------------- modo
    def set_active(self, on: bool) -> bool:
        """Change the pointer mode. Never notifies by itself.

        Notifications are emitted only by :meth:`toggle` (the user-facing
        on/off switch), so internal transitions -- mapping reload,
        shutdown, device removal -- stay silent.
        """
        if on == self.active:
            return self.active
        if on:
            if self._blocked_by_app():
                log("modo ponteiro: ativacao bloqueada (app em execucao)")
                return self.active
            self.active = True
            self.last_tick = time.monotonic()
            for k in self.acc:
                self.acc[k] = 0.0
            for k in self.acc_wheel:
                self.acc_wheel[k] = 0.0
            self.trigger_level.clear()
            if hasattr(self, "dpad_source_active"):
                self.dpad_source_active.clear()
            if self.mapping.grab:
                for dev in self.devices.values():
                    try:
                        dev.grab()
                    except OSError:
                        log(f"aviso: nao consegui pegar {dev.path}")
            self.sync_hat()
            for name in self.trigger_axes:
                self.eval_trigger(name)
        else:
            self.release_all()
            self.trigger_on.clear()
            self.trigger_level.clear()
            if self.mapping.grab:
                for dev in self.devices.values():
                    try:
                        dev.ungrab()
                    except OSError:
                        pass
            self.active = False
        return self.active

    def toggle(self) -> bool:
        """User-facing switch: change mode, persist state, notify the user."""
        state = self.set_active(not self.active)
        write_file(STATE_FILE, "on" if state else "off")
        log("modo ponteiro: " + ("LIGADO" if state else "DESLIGADO"))
        if getattr(self.mapping, "notify_enabled", True):
            notify_mode(state)
        return state

    # ------------------------------------------------------------ eventos
    def handle(self, dev: evdev.InputDevice, ev: evdev.InputEvent) -> None:
        if ev.type == ecodes.EV_KEY:
            self.on_key(ev.code, ev.value)
        elif ev.type == ecodes.EV_ABS:
            self.on_abs(dev, ev.code, ev.value)

    def on_key(self, code: int, value: int) -> None:
        if code in self.mapping.chord:
            if value:
                self.chord_pressed.add(code)
            else:
                self.chord_pressed.discard(code)

            if self.mapping.chord <= self.chord_pressed:
                if self.chord_since is None and not self.chord_fired:
                    if self.mapping.hold <= 0:
                        self.chord_fired = True
                        self.toggle()
                    else:
                        self.chord_since = time.monotonic()
                        log(f"atalho pressionado: mantenha por {self.mapping.hold:.1f}s")
            else:
                if self.chord_since is not None and not self.chord_fired:
                    log("atalho cancelado")
                self.chord_since = None
                self.chord_fired = False
            return

        if not self.active:
            return

        # D-pad como BTN_DPAD_* (EV_KEY) -> mesma acao logica do HAT.
        # Evita emissao duplicada quando o controle reporta os dois.
        logical = DPAD_KEY_TO_LOGICAL.get(code)
        if logical is not None and logical in self.mapping.logical_actions:
            action = self.mapping.logical_actions.get(logical)
            if action is None:
                return
            if value == 1:
                self._dpad_press(logical, "key")
            elif value == 0:
                self._dpad_release(logical, "key")
            if self.debug:
                log(f"{key_name(code)} -> {action[0]}:{key_name(action[1]) if action[0]=='key' else action[1]}")
            return
        # Sem mapeamento logico para DPAD_*: cai no mapeamento por botao (fallback).

        action = self.mapping.button_actions.get(code)
        if action is None:
            return
        if value == 1:
            self.press(action)
        elif value == 0:
            self.release(action)
        if self.debug and action:
            log(f"{key_name(code)} -> {action[0]}:{key_name(action[1]) if action[0]=='key' else action[1]}")

    def on_abs(self, dev: evdev.InputDevice, code: int, value: int) -> None:
        try:
            info = dev.absinfo(code)
        except OSError:
            return
        self.axes[code] = (value, info)
        if code in (ecodes.ABS_HAT0X, ecodes.ABS_HAT0Y):
            self.hat[code] = value
            if self.active:
                self.sync_hat()
            return
        for name, axis in self.trigger_axes.items():
            if code == axis:
                self.eval_trigger(name)
                return

    def eval_trigger(self, name: str) -> None:
        if not self.active:
            return
        action = self.mapping.logical_actions.get(name)
        axis = self.trigger_axes.get(name)
        if action is None or axis is None or axis not in self.axes:
            return
        value, info = self.axes[axis]
        span = info.max - info.min
        if span <= 0:
            return
        t = clamp((value - info.min) / span, 0.0, 1.0)
        if action[0] in ("wheel", "hwheel"):
            # gatilho analogico: nivel 0..1 com pequena zona morta
            self.trigger_level[name] = clamp((t - 0.10) / 0.90, 0.0, 1.0) if t >= 0.10 else 0.0
            return
        on = self.trigger_on.get(name, False)
        if not on and t >= 0.55:
            self.trigger_on[name] = True
            self.press(action)
        elif on and t <= 0.40:
            self.trigger_on[name] = False
            self.release(action)

    def sync_hat(self) -> None:
        for code, names in (
            (ecodes.ABS_HAT0X, (("DPAD_LEFT", -1), ("DPAD_RIGHT", 1))),
            (ecodes.ABS_HAT0Y, (("DPAD_UP", -1), ("DPAD_DOWN", 1))),
        ):
            value = self.hat.get(code, 0)
            for name, direction in names:
                if name not in self.mapping.logical_actions:
                    continue
                if value == direction:
                    self._dpad_press(name, "hat")
                else:
                    self._dpad_release(name, "hat")

    # -------------------------------------------------------------- injecao
    @staticmethod
    def _any_process_running(names: set[str]) -> bool:
        names_l = {n.lower() for n in names}
        try:
            entries = os.listdir("/proc")
        except OSError:
            return False
        for proc in entries:
            if not proc.isdigit():
                continue
            try:
                with open(f"/proc/{proc}/comm", encoding="utf-8", errors="ignore") as fh:
                    comm = fh.read().strip().lower()
            except OSError:
                continue
            for name in names_l:
                if comm == name or comm == name[:15]:
                    return True
        return False

    def _blocked_by_app(self) -> bool:
        apps = getattr(self.mapping, "inactive_while_apps", None)
        if not apps:
            return False
        now = time.monotonic()
        if now < self._blocked_apps_cache_until:
            return self._blocked_apps_cached
        self._blocked_apps_cache_until = now + 1.0
        self._blocked_apps_cached = self._any_process_running(apps)
        return self._blocked_apps_cached

    def _dpad_suppressed(self) -> bool:
        apps = getattr(self.mapping, "skip_dpad_apps", None)
        if not apps:
            return False
        now = time.monotonic()
        if now < self._skip_dpad_cache_until:
            return self._skip_dpad_cached
        self._skip_dpad_cache_until = now + 0.5
        try:
            classes = active_window_classes()
        except Exception:
            classes = set()
        if classes & apps:
            self._skip_dpad_cached = True
            return True
        # Fallback: alguns ambientes bloqueiam queryWindowInfo; se o processo
        # do app alvo estiver rodando, suprime o D-pad (melhor que duplicar).
        for name in apps:
            try:
                r = subprocess.run(["pgrep", "-ix", name], capture_output=True, timeout=0.5)
            except Exception:
                continue
            if r.returncode == 0:
                self._skip_dpad_cached = True
                return True
        self._skip_dpad_cached = False
        return False

    def _dpad_press(self, name: str, source: str) -> None:
        sources = self.dpad_source_active.setdefault(name, set())
        if sources:
            sources.add(source)
            return
        sources.add(source)
        if self._dpad_suppressed():
            return
        action = self.mapping.logical_actions.get(name)
        if action:
            self.press(action)

    def _dpad_release(self, name: str, source: str) -> None:
        sources = self.dpad_source_active.setdefault(name, set())
        sources.discard(source)
        if sources:
            return
        action = self.mapping.logical_actions.get(name)
        if action:
            self.release(action)

    def press(self, action) -> None:
        if not self.active or not action or action in self.pressed:
            return
        self.pressed.add(action)
        kind, code = action
        if kind in ("wheel", "hwheel"):
            self.held_scroll.add(action)
            return
        if kind == "mouse":
            self.mouse.write(ecodes.EV_KEY, code, 1)
            self.mouse.syn()
        else:
            self.keyboard.write(ecodes.EV_KEY, code, 1)
            self.keyboard.syn()
            now = time.monotonic()
            self.held_keys[code] = [now, now]

    def release(self, action) -> None:
        if not action or action not in self.pressed:
            return
        self.pressed.discard(action)
        kind, code = action
        if kind in ("wheel", "hwheel"):
            self.held_scroll.discard(action)
            return
        if kind == "mouse":
            self.mouse.write(ecodes.EV_KEY, code, 0)
            self.mouse.syn()
        else:
            self.keyboard.write(ecodes.EV_KEY, code, 0)
            self.keyboard.syn()
            self.held_keys.pop(code, None)

    def release_all(self) -> None:
        for action in list(self.pressed):
            self.release(action)
        self.held_scroll.clear()
        if hasattr(self, "dpad_source_active"):
            self.dpad_source_active.clear()

    def repeat(self, now: float) -> None:
        for code, stamp in list(self.held_keys.items()):
            if now - stamp[0] >= REPEAT_DELAY and now - stamp[1] >= REPEAT_RATE:
                self.keyboard.write(ecodes.EV_KEY, code, 2)
                self.keyboard.syn()
                stamp[1] = now

    # --------------------------------------------------------------- sticks
    @staticmethod
    def axis_norm(code: int, axes) -> float:
        if code not in axes:
            return 0.0
        value, info = axes[code]
        half = (info.max - info.min) / 2.0
        if half <= 0:
            return 0.0
        center = (info.max + info.min) / 2.0
        return clamp((value - center) / half, -1.0, 1.0)

    def shaped(self, x: float, y: float) -> tuple[float, float]:
        mag = math.hypot(x, y)
        dz = self.mapping.deadzone
        if mag <= dz or mag == 0.0:
            return 0.0, 0.0
        m = ((min(mag, 1.0) - dz) / (1.0 - dz)) ** self.mapping.curve
        return x / mag * m, y / mag * m

    @staticmethod
    def accumulate(acc: float, delta: float) -> float:
        if delta == 0.0:
            return acc
        if acc * delta < 0.0:
            acc = 0.0
        return clamp(acc + delta, -20.0, 20.0)

    def move(self, ux: float, uy: float, dt: float) -> None:
        self.acc[ecodes.REL_X] = self.accumulate(
            self.acc[ecodes.REL_X], ux * self.mapping.sensitivity * dt)
        self.acc[ecodes.REL_Y] = self.accumulate(
            self.acc[ecodes.REL_Y], uy * self.mapping.sensitivity * dt)
        dx = int(self.acc[ecodes.REL_X])
        dy = int(self.acc[ecodes.REL_Y])
        if dx or dy:
            if dx:
                self.mouse.write(ecodes.EV_REL, ecodes.REL_X, dx)
                self.acc[ecodes.REL_X] -= dx
            if dy:
                self.mouse.write(ecodes.EV_REL, ecodes.REL_Y, dy)
                self.acc[ecodes.REL_Y] -= dy
            self.mouse.syn()

    def add_wheel(self, kind: str, delta: float) -> None:
        code = ecodes.REL_WHEEL if kind == "wheel" else ecodes.REL_HWHEEL
        self.acc_wheel[code] = self.accumulate(self.acc_wheel[code], delta)
        value = int(self.acc_wheel[code])
        if value:
            self.mouse.write(ecodes.EV_REL, code, value)
            self.acc_wheel[code] -= value
            self.mouse.syn()

    def scroll(self, ux: float, uy: float, dt: float) -> None:
        speed = self.mapping.scroll_speed
        self.add_wheel("wheel", -uy * speed * dt)
        self.add_wheel("hwheel", ux * speed * dt)

    def tick(self, now: float) -> None:
        dt = now - self.last_tick
        self.last_tick = now

        # App bloqueado em execucao: forca modo inativo e reativa ao sair.
        if self._blocked_by_app():
            if self.active:
                log("modo ponteiro: desativado (app bloqueado em execucao)")
                self._auto_inactive_for_app = True
                self.set_active(False)
                write_file(STATE_FILE, "off")
            if not self.active or dt <= 0:
                return
        elif self._auto_inactive_for_app:
            self._auto_inactive_for_app = False
            log("modo ponteiro: reativado (app bloqueado encerrado)")
            self.set_active(True)
            write_file(STATE_FILE, "on")

        # atalho segurado: alterna somente depois de mapping.hold segundos
        if self.chord_since is not None and not self.chord_fired:
            if now - self.chord_since >= self.mapping.hold:
                self.chord_fired = True
                self.toggle()

        if not self.active or dt <= 0:
            return
        dt = min(dt, 0.05)
        if self.mapping.left_mode != "none":
            ux, uy = self.shaped(self.axis_norm(ecodes.ABS_X, self.axes),
                                 self.axis_norm(ecodes.ABS_Y, self.axes))
            (self.move if self.mapping.left_mode == "pointer" else self.scroll)(ux, uy, dt)
        if self.mapping.right_mode != "none":
            ux, uy = self.shaped(self.axis_norm(ecodes.ABS_RX, self.axes),
                                 self.axis_norm(ecodes.ABS_RY, self.axes))
            (self.move if self.mapping.right_mode == "pointer" else self.scroll)(ux, uy, dt)

        # scroll continuo: botoes mapeados para SCROLL_* e gatilhos analogicos
        speed = self.mapping.scroll_speed
        for action in list(self.held_scroll):
            self.add_wheel(action[0], action[1] * speed * dt)
        for name, level in list(self.trigger_level.items()):
            action = self.mapping.logical_actions.get(name)
            if action and action[0] in ("wheel", "hwheel") and level > 0:
                self.add_wheel(action[0], action[1] * level * speed * dt)

        self.repeat(now)

    # ----------------------------------------------------------------- loop
    def reload(self) -> None:
        log("recarregando mapeamento...")
        try:
            new = Mapping(self.mapping.path)
        except Exception as exc:  # noqa: BLE001
            log(f"erro no mapeamento, mantendo o anterior: {exc}")
            return
        self.set_active(False)
        self.mapping = new
        self.close_uinput()
        self.build_uinput()
        log("mapeamento recarregado")

    def shutdown(self) -> None:
        self.set_active(False)
        self.close_uinput()
        for path in list(self.devices):
            self.drop_device(path)
        for path in (PID_FILE, STATE_FILE):
            try:
                os.unlink(path)
            except OSError:
                pass
        log("encerrado")

    def run(self) -> None:
        signal.signal(signal.SIGUSR1, lambda *_: setattr(self, "pending_toggle", True))
        signal.signal(signal.SIGHUP, lambda *_: setattr(self, "pending_reload", True))
        signal.signal(signal.SIGTERM, lambda *_: setattr(self, "running", False))
        signal.signal(signal.SIGINT, lambda *_: setattr(self, "running", False))

        os.makedirs(RUNTIME_DIR, exist_ok=True)
        try:
            os.unlink(STATE_FILE)
        except OSError:
            pass
        write_file(PID_FILE, str(os.getpid()))

        log("daemon iniciado")
        log("atalho: " + "+".join(sorted(key_name(c) for c in self.mapping.chord))
            + (f" (segurar {self.mapping.hold:.1f}s)" if self.mapping.hold > 0 else " (imediato)"))

        # abre os controles antes de qualquer trabalho lento: evita perder
        # eventos (inclusive o proprio atalho) nos primeiros instantes
        self.refresh_devices()
        ensure_kwin_plugin_off()
        write_file(STATE_FILE, "off")

        try:
            while self.running:
                if self.pending_reload:
                    self.pending_reload = False
                    self.reload()
                if self.pending_toggle:
                    self.pending_toggle = False
                    self.toggle()

                self.refresh_devices()
                if self.devices:
                    try:
                        ready, _, _ = select.select(list(self.devices.values()), [], [], TICK)
                    except (OSError, ValueError):
                        for path in list(self.devices):
                            self.drop_device(path)
                        ready = []
                    for dev in ready:
                        try:
                            for ev in dev.read():
                                self.handle(dev, ev)
                        except OSError:
                            self.drop_device(dev.path)
                else:
                    time.sleep(0.05)
                self.tick(time.monotonic())
        finally:
            self.shutdown()
