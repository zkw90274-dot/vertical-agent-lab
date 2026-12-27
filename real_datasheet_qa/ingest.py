"""Ingest real datasheet PDFs into a local BM25 index.

The PDFs stay local and read-only; derived artifacts (page text, chunks, BM25
postings) are written to ``index/real_datasheet/`` which is gitignored.

Run:
    python real_datasheet_qa/ingest.py --pdf-dir <PDF_DIR>
    DATASHEET_PDF_DIR=<PDF_DIR> python real_datasheet_qa/ingest.py
    python real_datasheet_qa/ingest.py --pdf-dir <PDF_DIR> --only-manifest   # default

Default scope is the 30 documents listed in ``real_datasheet_qa/manifest.json``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.common import (  # noqa: E402
    DEFAULT_INDEX_DIR,
    DEFAULT_MANIFEST,
    is_safe_pdf_filename,
    normalize_page_text,
    write_json,
    write_jsonl,
)
from real_datasheet_qa.retriever import BM25Index  # noqa: E402

DEFAULT_MIN_CHARS = 500
DEFAULT_MAX_CHARS = 800


def resolve_pdf_dir(pdf_dir: str | None = None) -> Path:
    raw = (pdf_dir or os.getenv("DATASHEET_PDF_DIR", "")).strip()
    if not raw:
        raise ValueError(
            "PDF directory not provided. Pass --pdf-dir <PDF_DIR> or set DATASHEET_PDF_DIR."
        )
    path = Path(raw).expanduser()
    if not path.is_dir():
        raise FileNotFoundError(f"PDF directory does not exist: {path}")
    return path


def extract_pdf_pages(pdf_path: str | Path) -> list[str]:
    """Extract normalized text page by page with PyMuPDF."""
    import pymupdf  # local import: only PDF-dependent paths need it

    doc = pymupdf.open(str(pdf_path))
    try:
        return [normalize_page_text(page.get_text("text") or "") for page in doc]
    finally:
        doc.close()


def _split_long_block(block: str, max_chars: int) -> list[str]:
    """Split a single block longer than max_chars at sentence / word boundaries."""
    sentences = re.split(r"(?<=[.!?。！？；;])\s+", block)
    pieces: list[str] = []
    current = ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            buf = ""
            for word in sentence.split():
                if len(word) > max_chars:
                    if buf:
                        pieces.append(buf)
                        buf = ""
                    while len(word) > max_chars:
                        pieces.append(word[:max_chars])
                        word = word[max_chars:]
                    buf = word
                elif not buf:
                    buf = word
                elif len(buf) + 1 + len(word) <= max_chars:
                    buf = buf + " " + word
                else:
                    pieces.append(buf)
                    buf = word
            if buf:
                pieces.append(buf)
        elif not current:
            current = sentence
        elif len(current) + 1 + len(sentence) <= max_chars:
            current = current + " " + sentence
        else:
            pieces.append(current)
            current = sentence
    if current:
        pieces.append(current)
    return [p for p in pieces if p]


def chunk_page(
    doc: str,
    doc_id: str,
    page: int,
    text: str,
    min_chars: int = DEFAULT_MIN_CHARS,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> list[dict[str, Any]]:
    """Split one page's text into chunks of roughly min_chars..max_chars.

    Pages shorter than min_chars yield a single shorter chunk; every chunk is
    guaranteed to be <= max_chars.
    """
    if min_chars < 1 or max_chars < min_chars:
        raise ValueError("require 1 <= min_chars <= max_chars")
    if not text or not text.strip():
        return []
    raw_blocks = re.split(r"\n\s*\n", text)
    units: list[str] = []
    for block in raw_blocks:
        joined = " ".join(line.strip() for line in block.splitlines() if line.strip())
        if not joined:
            continue
        if len(joined) > max_chars:
            units.extend(_split_long_block(joined, max_chars))
        else:
            units.append(joined)
    if not units:
        return []

    chunks: list[str] = []
    current = ""
    for unit in units:
        if not current:
            current = unit
        elif len(current) + 1 + len(unit) <= max_chars:
            current = current + " " + unit
        else:
            chunks.append(current)
            current = unit
    if current:
        chunks.append(current)

    # merge a tiny tail into the previous chunk when it still fits
    if (
        len(chunks) >= 2
        and len(chunks[-1]) < min_chars
        and len(chunks[-2]) + 1 + len(chunks[-1]) <= max_chars
    ):
        chunks[-2] = chunks[-2] + " " + chunks[-1]
        chunks.pop()

    return [
        {
            "chunk_id": f"{doc_id}::p{page}::c{i}",
            "doc": doc,
            "doc_id": doc_id,
            "page": page,
            "chunk_index": i,
            "text": chunk_text,
            "char_count": len(chunk_text),
        }
        for i, chunk_text in enumerate(chunks)
    ]


def _sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _publish_staging(staging: Path, out_dir: Path) -> None:
    """Swap a fully built staging directory into place; roll back on failure."""
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    backup: Path | None = None
    try:
        if out_dir.exists():
            backup = out_dir.with_name(f".{out_dir.name}.old-{time.time_ns()}")
            os.replace(out_dir, backup)
        os.replace(staging, out_dir)
    except Exception:
        if backup is not None and backup.exists() and not out_dir.exists():
            try:
                os.replace(backup, out_dir)
            except OSError:
                pass
        raise
    if backup is not None:
        shutil.rmtree(backup, ignore_errors=True)


def build_index(
    pdf_dir: str | Path,
    manifest_path: str | Path = DEFAULT_MANIFEST,
    out_dir: str | Path = DEFAULT_INDEX_DIR,
    min_chars: int = DEFAULT_MIN_CHARS,
    max_chars: int = DEFAULT_MAX_CHARS,
    verify_sha256: bool = True,
    only_manifest: bool = True,
) -> dict[str, Any]:
    """Extract, chunk and index the manifest's selected documents.

    Everything is written to a sibling staging directory first (seeded from the
    existing index so unrelated artifacts such as ``embeddings/`` survive) and
    swapped into ``out_dir`` only after all files are complete. A failure while
    building leaves the previous index untouched.
    """
    if not only_manifest:
        raise NotImplementedError("v0.1 indexes the manifest's 30 selected documents only")
    pdf_dir = Path(pdf_dir)
    out_dir = Path(out_dir)
    manifest_file = Path(manifest_path)
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    selected: list[dict[str, Any]] = manifest["selected"]
    unsafe = [str(e.get("filename") or "") for e in selected if not is_safe_pdf_filename(str(e.get("filename") or ""))]
    if unsafe:
        raise ValueError("manifest contains unsafe PDF filenames: " + ", ".join(unsafe[:5]))

    missing = [e["filename"] for e in selected if not (pdf_dir / e["filename"]).is_file()]
    if missing:
        raise FileNotFoundError(
            "Missing PDFs in pdf dir: " + ", ".join(missing[:5]) + ("..." if len(missing) > 5 else "")
        )

    started = time.perf_counter()
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = out_dir.with_name(f".{out_dir.name}.staging-{os.getpid()}-{time.time_ns()}")
    try:
        if out_dir.exists():
            shutil.copytree(out_dir, staging)
        else:
            staging.mkdir(parents=True, exist_ok=True)
        pages_rows: list[dict[str, Any]] = []
        chunks: list[dict[str, Any]] = []
        doc_stats: list[dict[str, Any]] = []

        for entry in selected:
            pdf_path = pdf_dir / entry["filename"]
            if verify_sha256:
                actual = _sha256_path(pdf_path)
                if actual != entry["sha256"]:
                    raise ValueError(
                        f"sha256 mismatch for {entry['filename']}: manifest does not match file"
                    )
            page_texts = extract_pdf_pages(pdf_path)
            doc_chars = 0
            doc_chunks = 0
            for page_no, text in enumerate(page_texts, start=1):
                doc_chars += len(text)
                pages_rows.append(
                    {
                        "doc": entry["filename"],
                        "doc_id": entry["id"],
                        "page": page_no,
                        "text": text,
                        "char_count": len(text),
                    }
                )
                page_chunks = chunk_page(
                    entry["filename"], entry["id"], page_no, text, min_chars=min_chars, max_chars=max_chars
                )
                chunks.extend(page_chunks)
                doc_chunks += len(page_chunks)
            doc_stats.append(
                {
                    "id": entry["id"],
                    "filename": entry["filename"],
                    "pages": len(page_texts),
                    "text_chars": doc_chars,
                    "chunks": doc_chunks,
                    "outcome": "indexed" if doc_chunks > 0 else "empty_text",
                }
            )

        write_jsonl(staging / "pages.jsonl", pages_rows)
        write_jsonl(staging / "chunks.jsonl", chunks)
        bm25 = BM25Index.from_chunks(chunks)
        write_json(staging / "bm25.json", bm25.to_dict())

        elapsed = time.perf_counter() - started
        chunk_lens = [c["char_count"] for c in chunks]
        summary = {
            "schema_version": "0.1",
            "built_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "documents": len(doc_stats),
            "pages": len(pages_rows),
            "pages_with_text": sum(1 for p in pages_rows if p["char_count"] > 0),
            "chunks": len(chunks),
            "chunk_chars_min": min(chunk_lens) if chunk_lens else 0,
            "chunk_chars_mean": round(sum(chunk_lens) / len(chunk_lens), 1) if chunk_lens else 0.0,
            "chunk_chars_max": max(chunk_lens) if chunk_lens else 0,
            "vocab_size": len(bm25.postings),
            "tokenizer": "lowercase ASCII alnum runs (decimals kept) + CJK character bigrams",
            "bm25": {"k1": bm25.k1, "b": bm25.b, "avgdl": round(bm25.avgdl, 2)},
            "chunking": {"min_chars": min_chars, "max_chars": max_chars},
            "manifest_sha256": hashlib.sha256(manifest_file.read_bytes()).hexdigest(),
            "build_seconds": round(elapsed, 2),
            "docs": doc_stats,
        }
        write_json(staging / "index_meta.json", summary)
        _publish_staging(staging, out_dir)
        return summary
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ingest real datasheets into a BM25 index.")
    parser.add_argument(
        "--pdf-dir",
        default=None,
        help="directory containing the PDFs (falls back to DATASHEET_PDF_DIR)",
    )
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--out", default=str(DEFAULT_INDEX_DIR))
    parser.add_argument("--min-chars", type=int, default=DEFAULT_MIN_CHARS)
    parser.add_argument("--max-chars", type=int, default=DEFAULT_MAX_CHARS)
    parser.add_argument(
        "--only-manifest",
        action="store_true",
        help="index only the documents listed in manifest.json (default behavior)",
    )
    parser.add_argument(
        "--no-verify-sha256",
        action="store_true",
        help="skip checking PDF sha256 against manifest",
    )
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    try:
        pdf_dir = resolve_pdf_dir(args.pdf_dir)
        summary = build_index(
            pdf_dir,
            manifest_path=args.manifest,
            out_dir=args.out,
            min_chars=args.min_chars,
            max_chars=args.max_chars,
            verify_sha256=not args.no_verify_sha256,
            only_manifest=True,
        )
    except (ValueError, OSError, FileNotFoundError, NotImplementedError, RuntimeError) as exc:
        print(f"ERROR: {exc}")
        return 1
    print(f"Indexed {summary['documents']} documents, {summary['pages']} pages, {summary['chunks']} chunks")
    print(
        f"Chunk chars: min={summary['chunk_chars_min']} mean={summary['chunk_chars_mean']} "
        f"max={summary['chunk_chars_max']}"
    )
    print(
        f"BM25 vocab={summary['vocab_size']} k1={summary['bm25']['k1']} b={summary['bm25']['b']} "
        f"avgdl={summary['bm25']['avgdl']}"
    )
    print(f"Wrote index to {args.out} in {summary['build_seconds']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
