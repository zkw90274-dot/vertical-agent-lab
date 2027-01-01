#!/usr/bin/env python3
"""Compatibility entry — renamed to ``scripts/launch_desktop.py``.

Existing desktop shortcuts (「芯典 阅读台」) still point at
``pythonw.exe scripts/launch_web.py``. This file now only delegates to
``launch_desktop.py``: it launches the Rust + GPUI desktop app
(``xindian-desktop``), which starts or reuses the local Python API itself.
It no longer starts a browser and no longer launches ``web_app.py`` directly.

    python scripts/launch_web.py            # same as launch_desktop.py
    python scripts/launch_web.py --no-open  # legacy flag, accepted and ignored
"""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from launch_desktop import main as desktop_main  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    # Legacy ``--no-open`` (ensure only) is a no-op now: the app opens its own window.
    args = [arg for arg in args if arg != "--no-open"]
    return desktop_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
