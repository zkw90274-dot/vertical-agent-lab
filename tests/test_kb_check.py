"""Offline tests for the read-only knowledge-base consistency checker."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest

from real_datasheet_qa import kb_check  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_pdf_dir(monkeypatch):
    monkeypatch.delenv("DATASHEET_PDF_DIR", raising=False)
    monkeypatch.setattr(kb_check, "read_env_file", lambda: {})


def make_kb(tmp_path: Path, *, manifest_sha: bool = True):
    index = tmp_path / "index"
    index.mkdir()
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir()
    pdf_bytes = b"%PDF-1.4 synthetic demo"
    pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()
    (pdf_dir / "demo.pdf").write_bytes(pdf_bytes)
    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(
        json.dumps({"selected": [{"id": "demo", "filename": "demo.pdf", "sha256": pdf_sha}]}),
        encoding="utf-8",
    )
    meta = {
        "documents": 1,
        "pages": 2,
        "chunks": 1,
        "built_at_utc": "2026-12-20T04:42:04+00:00",
        "docs": [
            {
                "id": "demo",
                "filename": "demo.pdf",
                "pages": 2,
                "text_chars": 12,
                "chunks": 1,
                "outcome": "indexed",
            }
        ],
    }
    if manifest_sha:
        meta["manifest_sha256"] = hashlib.sha256(manifest_file.read_bytes()).hexdigest()
    (index / "index_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (index / "pages.jsonl").write_text('{"page": 1}\n{"page": 2}\n', encoding="utf-8")
    (index / "chunks.jsonl").write_text('{"chunk": 1}\n', encoding="utf-8")
    (index / "bm25.json").write_text("{}", encoding="utf-8")
    return index, manifest_file, pdf_dir


def _statuses(result):
    return {item["name"]: item["status"] for item in result["checks"]}


def test_run_checks_passes_with_manifest_sha_and_deep_pdf_hash(tmp_path):
    index, manifest, pdf_dir = make_kb(tmp_path)
    result = kb_check.run_checks(index, manifest, pdf_dir, deep=True)
    assert result["ok"] is True
    statuses = _statuses(result)
    assert statuses["index_files"] == "pass"
    assert statuses["row_counts"] == "pass"
    assert statuses["document_set"] == "pass"
    assert statuses["manifest_sha256"] == "pass"
    assert statuses["pdf_sha256"] == "pass"


def test_run_checks_warns_without_manifest_sha_and_pdf_dir(tmp_path):
    index, manifest, _pdf_dir = make_kb(tmp_path, manifest_sha=False)
    result = kb_check.run_checks(index, manifest, None, deep=False)
    assert result["ok"] is True
    statuses = _statuses(result)
    assert statuses["manifest_sha256"] == "warn"
    assert statuses["source_pdfs"] == "warn"


def test_run_checks_detects_count_manifest_and_pdf_mismatches(tmp_path):
    index, manifest, pdf_dir = make_kb(tmp_path)
    original_manifest = manifest.read_text(encoding="utf-8")

    (index / "chunks.jsonl").write_text("", encoding="utf-8")
    result = kb_check.run_checks(index, manifest, pdf_dir)
    assert result["ok"] is False and _statuses(result)["row_counts"] == "fail"
    (index / "chunks.jsonl").write_text('{"chunk": 1}\n', encoding="utf-8")

    manifest.write_text(original_manifest + " ", encoding="utf-8")
    result = kb_check.run_checks(index, manifest, pdf_dir)
    assert result["ok"] is False and _statuses(result)["manifest_sha256"] == "fail"
    manifest.write_text(original_manifest, encoding="utf-8")

    (pdf_dir / "demo.pdf").write_bytes(b"corrupted")
    result = kb_check.run_checks(index, manifest, pdf_dir, deep=True)
    assert result["ok"] is False and _statuses(result)["pdf_sha256"] == "fail"

    (index / "bm25.json").unlink()
    result = kb_check.run_checks(index, manifest, None)
    assert result["ok"] is False and "bm25.json" in result["checks"][0]["detail"]


def test_kb_check_cli_exit_codes(tmp_path):
    index, manifest, _pdf_dir = make_kb(tmp_path)
    assert kb_check.main(["--index", str(index), "--manifest", str(manifest)]) == 0
    (index / "pages.jsonl").write_text('{"page": 1}\n', encoding="utf-8")
    assert kb_check.main(["--index", str(index), "--manifest", str(manifest)]) == 1


def test_run_checks_handles_non_utf8_files_without_crashing(tmp_path):
    index, manifest, pdf_dir = make_kb(tmp_path)
    (index / "pages.jsonl").write_bytes(b"\xff\xfe\x00not utf8")
    result = kb_check.run_checks(index, manifest, pdf_dir)
    assert result["ok"] is False
    assert _statuses(result)["row_counts"] == "fail"
    assert kb_check.main(["--index", str(index), "--manifest", str(manifest)]) == 1


def test_run_checks_rejects_unsafe_manifest_filenames(tmp_path):
    index, manifest, pdf_dir = make_kb(tmp_path)
    manifest.write_text(
        json.dumps({"selected": [{"id": "x", "filename": "../outside.pdf", "sha256": "0" * 64}]}),
        encoding="utf-8",
    )
    result = kb_check.run_checks(index, manifest, pdf_dir)
    statuses = _statuses(result)
    assert result["ok"] is False and statuses["manifest_filenames"] == "fail"


def test_empty_or_incomplete_index_meta_is_a_failure(tmp_path):
    index, manifest, pdf_dir = make_kb(tmp_path)
    (index / "index_meta.json").write_text("{}", encoding="utf-8")
    result = kb_check.run_checks(index, manifest, pdf_dir)
    assert result["ok"] is False
    assert _statuses(result)["index_meta"] == "fail"

    meta = {
        "documents": 1,
        "pages": 1,
        "chunks": 1,
        "built_at_utc": "2026-12-20T04:42:04+00:00",
    }
    (index / "index_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    result2 = kb_check.run_checks(index, manifest, pdf_dir)
    assert result2["ok"] is False
    assert _statuses(result2)["documents_count"] == "fail"


def test_unsafe_manifest_filename_is_never_hashed(tmp_path, monkeypatch):
    index, manifest, pdf_dir = make_kb(tmp_path)
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"outside secret")
    manifest.write_text(
        json.dumps(
            {
                "selected": [
                    {"filename": "../outside.pdf", "sha256": hashlib.sha256(b"outside secret").hexdigest()}
                ]
            }
        ),
        encoding="utf-8",
    )
    hashed: list[Path] = []

    def tracking(path):
        hashed.append(Path(path))
        return kb_check._sha256_path(path)

    monkeypatch.setattr(kb_check, "_sha256_path", tracking)
    result = kb_check.run_checks(index, manifest, pdf_dir, deep=True)
    statuses = _statuses(result)
    assert result["ok"] is False and statuses["manifest_filenames"] == "fail"
    assert statuses["pdf_sha256"] == "warn"
    assert all(p.name != "outside.pdf" for p in hashed)


def test_deep_check_reports_unreadable_pdf_as_failure(tmp_path, monkeypatch):
    index, manifest, pdf_dir = make_kb(tmp_path)

    def boom(path):
        raise PermissionError("locked")

    monkeypatch.setattr(kb_check, "_sha256_path", boom)
    result = kb_check.run_checks(index, manifest, pdf_dir, deep=True)
    assert result["ok"] is False
    assert _statuses(result)["pdf_sha256"] == "fail"
