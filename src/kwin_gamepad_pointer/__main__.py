"""Allow ``python -m kwin_gamepad_pointer``."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
