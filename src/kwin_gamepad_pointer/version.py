"""Version resolution.

Semantic versioning derived from git commit count when available:
    1.0.<commit_count>

Falls back to the baked version for installed builds without .git.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

BAKED_VERSION = "1.0.10"
_MAJOR_MINOR = "1.0"


def _git_commit_count(start: Path) -> int | None:
    """Return total commit count for the repo containing *start*, or None."""
    try:
        root = start.resolve()
        # Walk up until we find .git or filesystem root.
        for candidate in (root, *root.parents):
            if (candidate / ".git").exists():
                root = candidate
                break
        else:
            return None
        r = subprocess.run(
            ["git", "rev-list", "--count", "HEAD"],
            cwd=str(root),
            capture_output=True,
            text=True,
            check=False,
        )
        if r.returncode != 0:
            return None
        return int(r.stdout.strip())
    except Exception:
        return None


def get_version() -> str:
    # Prefer git-derived version when running from a source checkout.
    count = _git_commit_count(Path(__file__).resolve().parent)
    if count is not None and count > 0:
        return f"{_MAJOR_MINOR}.{count}"
    try:
        from importlib.metadata import version as pkg_version

        return pkg_version("kwin-gamepad-pointer")
    except Exception:
        return BAKED_VERSION


__version__ = get_version()
