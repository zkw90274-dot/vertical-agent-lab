"""Offline tests for scripts/launch_desktop.py (path resolution and build)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import launch_desktop  # noqa: E402


def test_print_path_prefers_release_and_never_builds_or_launches(tmp_path, monkeypatch, capsys):
    release, debug = launch_desktop.candidate_paths(tmp_path)

    def forbidden(*args, **kwargs):
        raise AssertionError("--print-path must not build or launch")

    monkeypatch.setattr(launch_desktop.subprocess, "run", forbidden)
    monkeypatch.setattr(launch_desktop.subprocess, "Popen", forbidden)

    assert launch_desktop.resolve_executable(tmp_path) is None
    assert launch_desktop.main(["--print-path"], root=tmp_path) == 1
    assert capsys.readouterr().out.strip() == str(release)

    debug.parent.mkdir(parents=True)
    debug.write_bytes(b"debug")
    assert launch_desktop.resolve_executable(tmp_path) == debug
    assert launch_desktop.main(["--print-path"], root=tmp_path) == 0
    assert capsys.readouterr().out.strip() == str(debug)

    release.parent.mkdir(parents=True)
    release.write_bytes(b"release")
    assert launch_desktop.resolve_executable(tmp_path) == release
    assert launch_desktop.main(["--print-path"], root=tmp_path) == 0
    assert capsys.readouterr().out.strip() == str(release)


def test_ensure_only_builds_release_with_log_and_launch_flags(tmp_path, monkeypatch, capsys):
    target = launch_desktop.candidate_paths(tmp_path)[0]
    calls: list[tuple[list[str], dict]] = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        if len(calls) > 1:  # second attempt simulates a successful build
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"exe")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(launch_desktop.subprocess, "run", fake_run)

    # Exit code 0 without the artifact still counts as a failed build.
    assert launch_desktop.main(["--ensure-only"], root=tmp_path) == 1
    assert launch_desktop.main(["--ensure-only", "--print-path"], root=tmp_path) == 0
    assert capsys.readouterr().out.strip() == str(target)
    command, kwargs = calls[-1]
    assert command == ["cargo", "build", "--release", "-p", "xindian-desktop"]
    assert kwargs["cwd"] == str(tmp_path)
    assert (tmp_path / "logs" / "desktop-build.log").read_bytes().startswith(b"$ cargo build")

    captured: dict = {}

    def fake_popen(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return object()

    monkeypatch.setattr(launch_desktop.subprocess, "Popen", fake_popen)
    assert launch_desktop.main([], root=tmp_path) == 0
    assert captured["cmd"] == [str(target)]
    assert captured["kwargs"]["cwd"] == str(tmp_path)
    if sys.platform == "win32":
        flags = captured["kwargs"]["creationflags"]
        assert flags & getattr(subprocess, "DETACHED_PROCESS", 0)
