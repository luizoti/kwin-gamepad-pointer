"""Device discovery helpers and the interactive ``--listen`` mode."""

from __future__ import annotations

import select
import time

import evdev
from evdev import ecodes

from .engine import is_gamepad, is_virtual
from .util import key_name


def listen(include_virtual: bool) -> None:
    devs: dict[str, evdev.InputDevice] = {}
    print("Aperte botoes/mexa nos eixos. Ctrl+C para sair.", flush=True)
    try:
        while True:
            for path in evdev.list_devices():
                if path in devs:
                    continue
                try:
                    dev = evdev.InputDevice(path)
                except OSError:
                    continue
                if not is_gamepad(dev) or (not include_virtual and is_virtual(dev)):
                    dev.close()
                    continue
                devs[path] = dev
                print(f"\n== {dev.name} ({path}) ==", flush=True)
            if not devs:
                time.sleep(0.5)
                continue
            ready, _, _ = select.select(list(devs.values()), [], [], 0.5)
            for dev in ready:
                try:
                    for ev in dev.read():
                        if ev.type == ecodes.EV_KEY and ev.value == 1:
                            print(f"  {key_name(ev.code)}", flush=True)
                        elif ev.type == ecodes.EV_ABS and ev.code in (ecodes.ABS_HAT0X, ecodes.ABS_HAT0Y):
                            print(f"  {ecodes.bytype[ecodes.EV_ABS].get(ev.code, ev.code)} = {ev.value}", flush=True)
                except OSError:
                    devs.pop(dev.path, None)
    except KeyboardInterrupt:
        pass
