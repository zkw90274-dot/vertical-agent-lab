"""Offline tests for atomic index publishing and per-doc outcomes."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa import ingest  # noqa: E402


def make_manifest(tmp_path: Path):
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir()
    (pdf_dir / "demo.pdf").write_bytes(b"synthetic pdf bytes")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"selected": [{"id": "demo", "filename": "demo.pdf"}]}),
        encoding="utf-8",
    )
    return pdf_dir, manifest


def test_build_index_staging_preserves_embeddings_and_rolls_back_on_failure(tmp_path, monkeypatch):
    pdf_dir, manifest = make_manifest(tmp_path)
    out_dir = tmp_path / "index"
    (out_dir / "embeddings").mkdir(parents=True)
    (out_dir / "embeddings" / "vec.bin").write_bytes(b"keep")
    (out_dir / "index_meta.json").write_text('{"old": true}', encoding="utf-8")
    (out_dir / "pages.jsonl").write_text("old\n", encoding="utf-8")

    monkeypatch.setattr(ingest, "extract_pdf_pages", lambda path: ["supply voltage 3.3 V " * 30])
    summary = ingest.build_index(
        pdf_dir, manifest_path=manifest, out_dir=out_dir, verify_sha256=False
    )
    assert summary["documents"] == 1 and summary["chunks"] >= 1
    import hashlib
    assert summary["manifest_sha256"] == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert summary["docs"][0]["outcome"] == "indexed"
    assert (out_dir / "embeddings" / "vec.bin").read_bytes() == b"keep"

    before = {p.name: p.read_bytes() for p in out_dir.iterdir() if p.is_file()}

    def failing_extract(path):
        raise RuntimeError("boom during extraction")

    monkeypatch.setattr(ingest, "extract_pdf_pages", failing_extract)
    with pytest.raises(RuntimeError, match="boom"):
        ingest.build_index(pdf_dir, manifest_path=manifest, out_dir=out_dir, verify_sha256=False)
    after = {p.name: p.read_bytes() for p in out_dir.iterdir() if p.is_file()}
    assert after == before
    assert not list(tmp_path.glob(".index.staging-*"))
    assert not list(tmp_path.glob(".index.old-*"))


def test_build_index_rejects_unsafe_manifest_filename(tmp_path, monkeypatch):
    pdf_dir, manifest = make_manifest(tmp_path)
    manifest.write_text(
        json.dumps({"selected": [{"id": "demo", "filename": "../escape.pdf"}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(ingest, "extract_pdf_pages", lambda path: ["text " * 30])
    with pytest.raises(ValueError, match="unsafe"):
        ingest.build_index(pdf_dir, manifest_path=manifest, out_dir=tmp_path / "out", verify_sha256=False)
