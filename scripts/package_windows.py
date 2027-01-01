#!/usr/bin/env python3
"""Build the standalone Windows 11 x64 executable for 芯典.

The output ``dist/xindian-desktop-win11-x64.exe`` embeds:
- the release Rust + GPUI desktop client (``desktop/``, feature ``portable``);
- an official Python 3.11 embeddable runtime + the minimal FastAPI/uvicorn
  packages needed by the local API engine;
- the Python engine sources (``real_datasheet_qa/`` + ``shared/``);
- the read-only index files and frozen evaluation summaries.

No ``.env``, PDFs, history, trace or local paths are included. On first launch
the executable extracts the payload to ``%LOCALAPPDATA%\\Xindian\\engine`` and
starts the engine with the bundled Python interpreter.

Usage:
    python scripts/package_windows.py              # stage + build + dist
    python scripts/package_windows.py --stage-only # prepare/test payload only
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
CACHE = BUILD / "package-cache"
STAGE = BUILD / "portable" / "root"
PAYLOAD_DIR = ROOT / "desktop" / "portable"
PAYLOAD_ZIP = PAYLOAD_DIR / "payload.zip"
TARGET_DIR = BUILD / "portable-target"
DIST = ROOT / "dist"
APP_NAME = "xindian-desktop"
DIST_NAME = "xindian-desktop-win11-x64"

PYTHON_EMBED_URL = "https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip"
PYTHON_EMBED_SHA256 = "009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b"

# Minimal top-level modules and dist-info prefixes needed by web_app.py/ask.py.
TOP_MODULES = (
    "fastapi",
    "starlette",
    "uvicorn",
    "pydantic",
    "pydantic_core",
    "annotated_types",
    "annotated_doc",
    "anyio",
    "httpx",
    "httpcore",
    "h11",
    "idna",
    "certifi",
    "colorama",
    "click",
    "dotenv",
    "typing_inspection",
    "sse_starlette",
    "httpx2",
    "httpcore2",
    "truststore",
    "opentelemetry",
)
TOP_FILES = ("typing_extensions.py",)
DIST_PREFIXES = (
    "fastapi-",
    "starlette-",
    "uvicorn-",
    "pydantic-",
    "pydantic_core-",
    "annotated_types-",
    "annotated_doc-",
    "anyio-",
    "httpx-",
    "httpcore-",
    "h11-",
    "idna-",
    "certifi-",
    "python_dotenv-",
    "colorama-",
    "click-",
    "typing_extensions-",
    "typing_inspection-",
    "sse_starlette-",
    "httpx2-",
    "httpcore2-",
    "truststore-",
    "opentelemetry_api-",
    "opentelemetry-",
)

APP_TARGETS = (
    "manifest.json",
    "questions.jsonl",
    "eval_summary.json",
)
EXPERIMENT_SUMMARIES = (
    "experiments/h2_unicode/eval_summary.json",
    "experiments/h3_entity_routing/eval_summary.json",
    "experiments/h5_grounded_format/eval_summary.json",
    "experiments/h6_max_tokens/eval_summary.json",
)
INDEX_FILES = ("index_meta.json", "pages.jsonl", "chunks.jsonl", "bm25.json")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def ensure_embed_zip() -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    target = CACHE / "python-3.11.9-embed-amd64.zip"
    if not target.is_file() or sha256_file(target) != PYTHON_EMBED_SHA256:
        print(f"Downloading {PYTHON_EMBED_URL} ...")
        tmp = target.with_suffix(".tmp")
        with urllib.request.urlopen(PYTHON_EMBED_URL, timeout=120) as response, tmp.open("wb") as out:
            shutil.copyfileobj(response, out)
        actual = sha256_file(tmp)
        if actual != PYTHON_EMBED_SHA256:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"Python embeddable SHA256 mismatch: {actual}")
        tmp.replace(target)
    return target


def copy_site_packages(site_src: Path, site_dst: Path) -> None:
    site_dst.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for entry in sorted(site_src.iterdir()):
        name = entry.name
        low = name.lower()
        wanted = (
            name in TOP_MODULES
            or name in TOP_FILES
            or (entry.is_dir() and name in TOP_MODULES)
            or any(low.startswith(prefix) for prefix in DIST_PREFIXES)
        )
        if not wanted:
            continue
        if entry.is_dir():
            shutil.copytree(
                entry,
                site_dst / name,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
            )
        else:
            shutil.copy2(entry, site_dst / name)
        copied.append(name)
    missing = [m for m in TOP_MODULES if not (site_dst / m).exists()]
    if missing:
        raise RuntimeError(f"Missing site-packages modules: {missing}")
    print(f"copied {len(copied)} site-packages entries")


def copy_app_files() -> None:
    app_src = ROOT / "real_datasheet_qa"
    app_dst = STAGE / "real_datasheet_qa"
    app_dst.mkdir(parents=True, exist_ok=True)
    for path in sorted(app_src.glob("*.py")):
        shutil.copy2(path, app_dst / path.name)
    for name in APP_TARGETS:
        shutil.copy2(app_src / name, app_dst / name)
    for rel in EXPERIMENT_SUMMARIES:
        src = app_src / rel
        dst = app_dst / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    shared_src = ROOT / "shared"
    shared_dst = STAGE / "shared"
    shared_dst.mkdir(parents=True, exist_ok=True)
    for path in sorted(shared_src.glob("*.py")):
        shutil.copy2(path, shared_dst / path.name)
    index_src = ROOT / "index" / "real_datasheet"
    index_dst = STAGE / "index" / "real_datasheet"
    index_dst.mkdir(parents=True, exist_ok=True)
    for name in INDEX_FILES:
        shutil.copy2(index_src / name, index_dst / name)


def stage_runtime() -> Path:
    if STAGE.parent.exists():
        shutil.rmtree(STAGE.parent)
    scripts = STAGE / ".venv" / "Scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    embed = ensure_embed_zip()
    with zipfile.ZipFile(embed) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            # The official embeddable zip is flat; reject any unexpected path.
            if "/" in info.filename or "\\" in info.filename or info.filename.startswith(".."):
                raise RuntimeError(f"Unexpected embeddable entry: {info.filename}")
            out = scripts / info.filename
            out.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as src, out.open("wb") as dst:
                shutil.copyfileobj(src, dst)
    pth = scripts / "python311._pth"
    pth.write_text(
        "python311.zip\r\n.\r\n..\\Lib\\site-packages\r\n..\\..\r\n",
        encoding="ascii",
    )
    copy_site_packages(ROOT / ".venv" / "Lib" / "site-packages", STAGE / ".venv" / "Lib" / "site-packages")
    copy_app_files()

    # Verify the staged runtime before embedding it.
    python = scripts / "python.exe"
    env = os.environ.copy()
    env.pop("DATASHEET_PDF_DIR", None)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    check = subprocess.run(
        [
            str(python),
            "-c",
            "import fastapi, uvicorn, starlette, pydantic, httpx, dotenv; "
            "import real_datasheet_qa.web_app, shared.config; print('STAGE_IMPORT_OK')",
        ],
        cwd=STAGE,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check.returncode != 0 or "STAGE_IMPORT_OK" not in check.stdout:
        raise RuntimeError(f"Staged Python import check failed:\n{check.stdout}\n{check.stderr}")
    kb = subprocess.run(
        [str(python), "real_datasheet_qa/kb_check.py"],
        cwd=STAGE,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if kb.returncode != 0 or "0 failures" not in kb.stdout:
        raise RuntimeError(f"Staged kb_check failed:\n{kb.stdout}\n{kb.stderr}")
    print("staged runtime checks: IMPORT_OK + kb_check PASS")
    return STAGE


def write_payload() -> Path:
    PAYLOAD_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PAYLOAD_ZIP.with_suffix(".tmp")
    files = sorted(p for p in STAGE.rglob("*") if p.is_file())
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            archive.write(path, path.relative_to(STAGE).as_posix())
    tmp.replace(PAYLOAD_ZIP)
    print(
        f"payload: {len(files)} files, {PAYLOAD_ZIP.stat().st_size / (1024 * 1024):.1f} MiB, "
        f"sha256 {sha256_file(PAYLOAD_ZIP)[:16]}..."
    )
    return PAYLOAD_ZIP


def build_exe() -> Path:
    env = os.environ.copy()
    env["CARGO_TARGET_DIR"] = str(TARGET_DIR)
    command = [
        "cargo",
        "build",
        "--release",
        "-p",
        APP_NAME,
        "--features",
        "portable",
    ]
    print("running:", " ".join(command))
    subprocess.run(command, cwd=ROOT, env=env, check=True)
    built = TARGET_DIR / "release" / f"{APP_NAME}.exe"
    if not built.is_file():
        raise RuntimeError(f"Expected binary not found: {built}")
    return built


def write_dist(exe: Path) -> None:
    DIST.mkdir(parents=True, exist_ok=True)
    out_exe = DIST / f"{DIST_NAME}.exe"
    shutil.copy2(exe, out_exe)
    readme = """芯典 · 数据手册阅读台 — Windows 11 x64 独立版
================================================

运行
----
1. 双击 xindian-desktop-win11-x64.exe。
2. 首次启动会把内置运行环境（精简 Python 3.11 + 引擎 + 30 份手册索引）解压到
   %LOCALAPPDATA%\\Xindian\\engine，随后自动启动本地 API 引擎并打开桌面窗口。
   无需安装 Python、Rust、Node 或浏览器。
3. 在「设置」中填写本地/兼容 OpenAI 网关地址、模型与 API Key 并保存；配置保存在
   %LOCALAPPDATA%\\Xindian\\engine\\.env（API Key 不会回显）。问答/评测/设置均可用。

可选环境变量
------------
XINDIAN_API_PORT      本地 API 端口（默认 8765）
XINDIAN_API_URL       连接已有本地 API 地址（此时不自动启动内置引擎）
XINDIAN_PORTABLE_DIR  覆盖解压目录（默认 %LOCALAPPDATA%\\Xindian\\engine）
XINDIAN_PREFS_PATH    覆盖界面偏好文件路径

说明与限制
----------
- 仅支持 Windows 11 x64（原生 DirectX 11 + 内嵌 CPython 3.11 x64）。
- 程序未做代码签名；首次运行如出现 Windows SmartScreen 提示，请核对 SHA256 后运行。
- 首次解压约需数秒，占用 %LOCALAPPDATA%\\Xindian\\engine 约 100 MB；升级新版本时
  会覆盖引擎与索引，但保留同目录的 .env 与 index/recent_qa 用户数据。
- 数据手册 PDF 不随包分发；内置只读索引与评测产物来自本仓库公开提交内容。
- 第三方组件：Python 3.11（PSF License，见引擎目录 LICENSE.txt）与各 Python 包
  （dist-info 内附带许可证）；GPUI / GPUI Kit（Apache-2.0）。
"""
    (DIST / "README-Windows.txt").write_text(readme, encoding="utf-8")
    zip_out = DIST / f"{DIST_NAME}.zip"
    with zipfile.ZipFile(zip_out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.write(out_exe, out_exe.name)
        archive.write(DIST / "README-Windows.txt", "README-Windows.txt")
    sums = []
    for path in (out_exe, zip_out):
        sums.append(f"{sha256_file(path)}  {path.name}")
    (DIST / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    print(f"dist exe: {out_exe} ({out_exe.stat().st_size / (1024 * 1024):.1f} MiB)")
    print(f"dist zip: {zip_out} ({zip_out.stat().st_size / (1024 * 1024):.1f} MiB)")
    print("\n".join(sums))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage-only", action="store_true", help="prepare and verify runtime payload only")
    args = parser.parse_args(argv)
    if sys.platform != "win32":
        print("Windows packaging must run on Windows (Win11 x64).", file=sys.stderr)
        return 2
    stage_runtime()
    write_payload()
    if args.stage_only:
        return 0
    built = build_exe()
    write_dist(built)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
