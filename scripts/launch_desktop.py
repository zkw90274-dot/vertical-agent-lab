#!/usr/bin/env python3
"""Desktop launcher for 芯典 · 数据手册阅读台 (Rust + GPUI desktop app).

Locates the ``xindian-desktop`` executable built from the ``desktop/`` crate,
preferring ``target/release/xindian-desktop.exe`` and falling back to
``target/debug/xindian-desktop.exe``. When neither exists it builds the
release binary with ``cargo build --release -p xindian-desktop`` (output goes
to ``logs/desktop-build.log``), then starts the app detached from the console
(``cwd`` = repository root) and returns immediately.

The desktop app starts or reuses the local Python API itself, so this launcher
never opens a browser, never starts the Python server directly and never reads
``.env``. Safe to double-click repeatedly or run from a shortcut (including
``pythonw.exe``, where there is no console).

    python scripts/launch_desktop.py               # ensure built, then launch
    python scripts/launch_desktop.py --ensure-only # ensure built, do not launch
    python scripts/launch_desktop.py --print-path  # print resolved exe path
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "xindian-desktop"
APP_TITLE = "芯典"
BUILD_LOG = Path("logs") / "desktop-build.log"
LAUNCH_LOG = Path("logs") / "desktop-launch.log"


def exe_name() -> str:
    """Platform executable suffix for the desktop binary."""
    return f"{APP_NAME}.exe" if sys.platform == "win32" else APP_NAME


def candidate_paths(root: Path = ROOT) -> list[Path]:
    """Executable locations in preference order: release, then debug."""
    name = exe_name()
    return [root / "target" / "release" / name, root / "target" / "debug" / name]


def resolve_executable(root: Path = ROOT) -> Path | None:
    """Return the first existing desktop executable, or ``None``."""
    for candidate in candidate_paths(root):
        if candidate.is_file():
            return candidate
    return None


def _write_launch_log(message: str, root: Path) -> None:
    try:
        log_path = root / LAUNCH_LOG
        log_path.parent.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(f"[{stamp}] {message}\n")
    except OSError:
        pass


def notify_error(message: str, *, root: Path = ROOT, dialog: bool = True) -> None:
    """Report a launch failure to a log, stderr, and (for shortcuts) a dialog."""
    _write_launch_log(message, root)
    try:
        print(message, file=sys.stderr)
    except Exception:  # noqa: BLE001 - pythonw may not have stderr
        pass
    if dialog and sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, message, APP_TITLE, 0x10)
        except Exception:  # noqa: BLE001 - dialog is best effort
            pass


def build_release(root: Path = ROOT) -> Path:
    """Build ``xindian-desktop`` in release mode; return the produced path."""
    log_path = root / BUILD_LOG
    log_path.parent.mkdir(parents=True, exist_ok=True)
    command = ["cargo", "build", "--release", "-p", APP_NAME]
    target = candidate_paths(root)[0]
    try:
        with log_path.open("wb") as log_file:
            log_file.write(("$ " + " ".join(command) + "\n").encode("utf-8"))
            log_file.flush()
            completed = subprocess.run(
                command,
                cwd=str(root),
                stdin=subprocess.DEVNULL,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                check=False,
            )
    except OSError as exc:
        raise RuntimeError(f"无法运行 cargo：{exc}（日志：{log_path}）") from exc
    # Trust the product, not only the exit code: the binary must exist.
    if completed.returncode != 0 or not target.is_file():
        raise RuntimeError(
            f"构建 {APP_NAME} 失败（退出码 {completed.returncode}），详见 {log_path}"
        )
    return target


def ensure_executable(root: Path = ROOT) -> Path:
    """Return an existing executable, building the release binary if needed."""
    found = resolve_executable(root)
    if found is not None:
        return found
    return build_release(root)


def launch(executable: Path, root: Path = ROOT) -> subprocess.Popen:
    """Start the desktop app without blocking and without a console window."""
    kwargs: dict = {
        "cwd": str(root),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if sys.platform == "win32":
        # DETACHED_PROCESS: no console window and survives the launcher exiting.
        kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen([str(executable)], **kwargs)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="芯典桌面端启动器（Rust + GPUI）")
    parser.add_argument(
        "--ensure-only",
        action="store_true",
        help="只确保可执行文件存在（必要时构建），不启动应用",
    )
    parser.add_argument(
        "--print-path",
        action="store_true",
        help="输出解析到的可执行文件路径（未构建时输出预期路径并返回 1）；不构建、不启动",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, *, root: Path = ROOT) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    headless = args.ensure_only or args.print_path
    try:
        if args.ensure_only:
            executable = ensure_executable(root)
        else:
            executable = resolve_executable(root)
            if executable is None:
                if args.print_path:
                    print(candidate_paths(root)[0])
                    notify_error(
                        f"未找到 {APP_NAME}，请先构建："
                        f"cargo build --release -p {APP_NAME}"
                        "（或运行 python scripts/launch_desktop.py --ensure-only）",
                        root=root,
                        dialog=False,
                    )
                    return 1
                executable = build_release(root)
        if args.print_path:
            print(executable)
            return 0
        if args.ensure_only:
            return 0
        launch(executable, root)
        return 0
    except Exception as exc:  # noqa: BLE001 - reported to the user / log
        notify_error(f"无法启动芯典桌面端：{exc}", root=root, dialog=not headless)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
