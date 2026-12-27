"""CLI-only snapshots and rollback for the local derived index.

The web UI never exposes snapshot or restore endpoints: these are explicit
command-line operations for a local single-user index (``index/*`` is ignored
by git). Snapshots live under ``<index_dir>/../snapshots/<name>/`` by default.

Run:
    python real_datasheet_qa/index_snapshot.py create
    python real_datasheet_qa/index_snapshot.py list
    python real_datasheet_qa/index_snapshot.py restore <name>
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.common import DEFAULT_INDEX_DIR  # noqa: E402

SNAPSHOT_META = "snapshot_meta.json"
REQUIRED_INDEX_FILES = ("index_meta.json", "pages.jsonl", "chunks.jsonl", "bm25.json")


def _missing_required(index_path: Path) -> list[str]:
    return [name for name in REQUIRED_INDEX_FILES if not (index_path / name).is_file()]


def _safe_snapshot_dir(root: Path, name: str) -> Path:
    clean = str(name or "")
    if (
        not clean
        or clean != clean.strip()
        or clean in (".", "..")
        or clean.startswith(".")
        or clean.endswith((".", " "))
        or ":" in clean
        or any(sep in clean for sep in ("/", "\\"))
    ):
        raise ValueError("无效的快照名称")
    root_resolved = root.resolve()
    candidate = (root_resolved / clean).resolve()
    if candidate.parent != root_resolved:
        raise ValueError("无效的快照名称")
    return candidate


def snapshot_root_for(index_dir: str | Path, snapshot_root: str | Path | None = None) -> Path:
    if snapshot_root is not None:
        return Path(snapshot_root)
    return Path(index_dir).resolve().parent / "snapshots"


def _read_meta(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _unique_name(root: Path, index_name: str) -> str:
    base = f"{index_name}-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}"
    candidate = base
    counter = 1
    while (root / candidate).exists():
        counter += 1
        candidate = f"{base}-{counter}"
    return candidate


def create_snapshot(
    index_dir: str | Path = DEFAULT_INDEX_DIR,
    snapshot_root: str | Path | None = None,
) -> dict[str, Any]:
    """Copy the current index into a timestamped snapshot directory."""
    index_path = Path(index_dir)
    if not index_path.is_dir():
        raise FileNotFoundError("索引目录不存在，无法创建快照")
    missing = _missing_required(index_path)
    if missing:
        raise FileNotFoundError("索引不完整（缺少 " + ", ".join(missing) + "），无法创建快照")
    root = snapshot_root_for(index_path, snapshot_root)
    root.mkdir(parents=True, exist_ok=True)
    name = _unique_name(root, index_path.name)
    target = root / name
    staging = root / f".{name}.tmp-{os.getpid()}-{time.time_ns()}"
    try:
        shutil.copytree(index_path, staging)
        meta = _read_meta(index_path / "index_meta.json") or {}
        payload = {
            "name": name,
            "created_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "source_index": index_path.name,
            "built_at_utc": meta.get("built_at_utc"),
            "documents": meta.get("documents"),
            "pages": meta.get("pages"),
            "chunks": meta.get("chunks"),
        }
        (staging / SNAPSHOT_META).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        os.replace(staging, target)
        return {**payload, "path": str(target)}
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def list_snapshots(
    index_dir: str | Path = DEFAULT_INDEX_DIR,
    snapshot_root: str | Path | None = None,
) -> list[dict[str, Any]]:
    """List snapshots newest first; tolerates missing or partial directories."""
    root = snapshot_root_for(index_dir, snapshot_root)
    if not root.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name, reverse=True):
        if not child.is_dir() or child.name.startswith("."):
            continue
        meta = _read_meta(child / SNAPSHOT_META) or {}
        rows.append(
            {
                "name": child.name,
                "created_at_utc": meta.get("created_at_utc"),
                "built_at_utc": meta.get("built_at_utc"),
                "documents": meta.get("documents"),
                "pages": meta.get("pages"),
                "chunks": meta.get("chunks"),
                "valid": not _missing_required(child),
            }
        )
    return rows


def restore_snapshot(
    name: str,
    index_dir: str | Path = DEFAULT_INDEX_DIR,
    snapshot_root: str | Path | None = None,
) -> dict[str, Any]:
    """Replace the index with a snapshot via a staged atomic directory swap."""
    clean = str(name or "")
    root = snapshot_root_for(index_dir, snapshot_root)
    snapshot = _safe_snapshot_dir(root, clean)
    if not snapshot.is_dir():
        raise FileNotFoundError("快照不存在")
    missing = _missing_required(snapshot)
    if missing:
        raise FileNotFoundError("快照不完整（缺少 " + ", ".join(missing) + "）")
    for child in snapshot.rglob("*"):
        if child.is_symlink():
            raise ValueError("快照包含符号链接，已拒绝恢复")
    try:
        meta = json.loads((snapshot / "index_meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise ValueError("快照 index_meta.json 无法解析") from exc
    if not isinstance(meta, dict) or not isinstance(meta.get("chunks"), int):
        raise ValueError("快照 index_meta.json 缺少必要字段")
    index_path = Path(index_dir)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    staging = index_path.with_name(f".{index_path.name}.restore-{os.getpid()}-{time.time_ns()}")
    try:
        shutil.copytree(snapshot, staging, ignore=shutil.ignore_patterns(SNAPSHOT_META))
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    backup: Path | None = None
    published = False
    try:
        if index_path.exists():
            backup = index_path.with_name(f".{index_path.name}.pre-restore-{time.time_ns()}")
            os.replace(index_path, backup)
        os.replace(staging, index_path)
        published = True
    except Exception:
        if backup is not None and backup.exists() and not index_path.exists():
            try:
                os.replace(backup, index_path)
            except OSError:
                pass
        raise
    finally:
        if not published:
            shutil.rmtree(staging, ignore_errors=True)
    if backup is not None:
        shutil.rmtree(backup, ignore_errors=True)
    return {"ok": True, "name": clean, "restored_to": index_path.name}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Snapshot / list / restore the local datasheet index.")
    parser.add_argument("--index", default=str(DEFAULT_INDEX_DIR))
    parser.add_argument("--snapshots-root", default=None)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("create", help="copy the current index into a timestamped snapshot")
    sub.add_parser("list", help="list available snapshots")
    restore = sub.add_parser("restore", help="replace the current index with a snapshot")
    restore.add_argument("name")
    args = parser.parse_args(argv)

    try:
        if args.command == "create":
            row = create_snapshot(args.index, args.snapshots_root)
            print(f"created snapshot: {row['name']} ({row['documents']} docs, {row['chunks']} chunks)")
            return 0
        if args.command == "list":
            rows = list_snapshots(args.index, args.snapshots_root)
            if not rows:
                print("no snapshots")
                return 0
            for row in rows:
                state = "valid" if row["valid"] else "INCOMPLETE"
                print(
                    f"{row['name']}  {state}  created={row['created_at_utc']}  "
                    f"docs={row['documents']} pages={row['pages']} chunks={row['chunks']}"
                )
            return 0
        if args.command == "restore":
            restore_snapshot(args.name, args.index, args.snapshots_root)
            print(f"restored snapshot: {args.name}")
            return 0
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"ERROR: {exc}")
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
