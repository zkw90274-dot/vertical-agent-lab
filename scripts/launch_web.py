#!/usr/bin/env python3
"""Desktop launcher for 芯典 · 数据手册阅读台 (browser UI).

If the local server is already answering on 127.0.0.1:8765 it only opens the
browser; otherwise it starts ``real_datasheet_qa/web_app.py`` hidden (no
console window on Windows), waits for it to become ready, then opens the
browser. Safe to double-click repeatedly or run from a shortcut.

    python scripts/launch_web.py            # ensure running + open browser
    python scripts/launch_web.py --no-open  # ensure running only (tests)
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
PORT = 8765
URL = f"http://{HOST}:{PORT}/"
APP_TITLE = "芯典"
WAIT_SECONDS = 25.0


def is_running(timeout: float = 1.0) -> bool:
    """True when our API answers with the expected metadata shape."""
    try:
        with urllib.request.urlopen(f"{URL}api/meta", timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - any failure means "not ready yet"
        return False
    return isinstance(data, dict) and all(k in data for k in ("app", "states", "phases"))


def server_python() -> Path:
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python", "Scripts/python.exe", "bin/python"):
        candidate = ROOT / rel
        if candidate.is_file():
            return candidate
    return Path(sys.executable)


def start_server() -> subprocess.Popen:
    command = [
        str(server_python()),
        str(ROOT / "real_datasheet_qa" / "web_app.py"),
        "--no-browser",
        "--host",
        HOST,
        "--port",
        str(PORT),
    ]
    kwargs: dict = {
        "cwd": str(ROOT),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(command, **kwargs)


def notify_error(message: str) -> None:
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, message, APP_TITLE, 0x10)
            return
        except Exception:  # noqa: BLE001
            pass
    print(message, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    no_open = "--no-open" in args
    if not is_running():
        try:
            start_server()
        except Exception as exc:  # noqa: BLE001 - reported to the user
            notify_error(f"无法启动本地服务：{exc}")
            return 1
        deadline = time.time() + WAIT_SECONDS
        while time.time() < deadline and not is_running():
            time.sleep(0.25)
        if not is_running():
            notify_error(
                "本地服务未能在指定时间内启动。\n"
                "请在本项目目录运行 python real_datasheet_qa/web_app.py 查看错误。"
            )
            return 1
    if not no_open:
        webbrowser.open(URL)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
