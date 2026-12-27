"""Offline tests for CLI-only index snapshots and rollback."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa import index_snapshot  # noqa: E402


def make_index(tmp_path: Path) -> Path:
    index = tmp_path / "index" / "real_datasheet"
    index.mkdir(parents=True)
    (index / "index_meta.json").write_text(
        json.dumps(
            {
                "built_at_utc": "2026-12-20T04:42:04+00:00",
                "documents": 1,
                "pages": 1,
                "chunks": 1,
            }
        ),
        encoding="utf-8",
    )
    (index / "bm25.json").write_text("{}", encoding="utf-8")
    (index / "pages.jsonl").write_text("{}\n", encoding="utf-8")
    (index / "chunks.jsonl").write_text("{}\n", encoding="utf-8")
    (index / "embeddings").mkdir()
    (index / "embeddings" / "vec.npy").write_bytes(b"abc")
    return index


def test_create_list_restore_roundtrip(tmp_path):
    index = make_index(tmp_path)
    created = index_snapshot.create_snapshot(index)
    snapshot_root = tmp_path / "index" / "snapshots"
    snapshot = snapshot_root / created["name"]
    assert (snapshot / "snapshot_meta.json").is_file()
    assert (snapshot / "embeddings" / "vec.npy").is_file()

    listed = index_snapshot.list_snapshots(index)
    assert listed[0]["name"] == created["name"] and listed[0]["valid"] is True

    (index / "index_meta.json").write_text('{"changed": true}', encoding="utf-8")
    (index / "embeddings" / "vec.npy").unlink()
    restored = index_snapshot.restore_snapshot(created["name"], index)
    assert restored["ok"] is True
    assert json.loads((index / "index_meta.json").read_text(encoding="utf-8"))["documents"] == 1
    assert (index / "embeddings" / "vec.npy").read_bytes() == b"abc"
    assert not (index / "snapshot_meta.json").exists()
    assert list(index.parent.glob(".*pre-restore*")) == []


def test_snapshot_validation_and_missing_index(tmp_path):
    index = make_index(tmp_path)
    with pytest.raises(FileNotFoundError):
        index_snapshot.create_snapshot(tmp_path / "missing")
    index_snapshot.create_snapshot(index)
    with pytest.raises(ValueError):
        index_snapshot.restore_snapshot("../escape", index)
    with pytest.raises(FileNotFoundError):
        index_snapshot.restore_snapshot("missing", index)
    assert index_snapshot.main(["--index", str(index), "list"]) == 0
    assert index_snapshot.main(["--index", str(index), "restore", "missing"]) == 1


def test_snapshot_requires_complete_index_and_rejects_unsafe_names(tmp_path):
    index = make_index(tmp_path)
    (index / "chunks.jsonl").unlink()
    with pytest.raises(FileNotFoundError):
        index_snapshot.create_snapshot(index)
    (index / "chunks.jsonl").write_text("{}\n", encoding="utf-8")
    created = index_snapshot.create_snapshot(index)
    snapshot = tmp_path / "index" / "snapshots" / created["name"]
    (snapshot / "pages.jsonl").unlink()
    with pytest.raises(FileNotFoundError):
        index_snapshot.restore_snapshot(created["name"], index)
    assert index_snapshot.list_snapshots(index)[0]["valid"] is False
    for bad in ("C:", "C:foo", "name.", "name ", ".hidden", "a/b"):
        with pytest.raises(ValueError):
            index_snapshot.restore_snapshot(bad, index)
