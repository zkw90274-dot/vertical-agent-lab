"""Build a local hybrid index from PDFs or text files.

Run:
    python week05/ingest.py
    python week05/ingest.py --docs path/to/datasheets --out week05/index
    python week05/ingest.py --docs path/to/datasheets --sources sources.json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from week05.rag import (  # noqa: E402
    build_index_from_docs,
    build_manifest,
    load_source_urls,
    save_index,
)

DEFAULT_DOCS = ROOT / "week05" / "sample_docs"
DEFAULT_OUT = ROOT / "week05" / "index"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 5 Datasheet ingestion (reference implementation)."
    )
    parser.add_argument("--docs", default=str(DEFAULT_DOCS))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument(
        "--sources",
        default=None,
        help="optional JSON map: filename/stem -> source URL",
    )
    parser.add_argument("--max-tokens", type=int, default=500)
    parser.add_argument("--overlap", type=int, default=70)
    parser.add_argument(
        "--reset",
        action="store_true",
        help="remove old chunks.jsonl and manifest.json in --out first",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.max_tokens < 1:
        print("ERROR: --max-tokens must be >= 1")
        return 1
    if args.overlap < 0 or args.overlap >= args.max_tokens:
        print("ERROR: --overlap must be >= 0 and < --max-tokens")
        return 1

    output = Path(args.out)
    if args.reset:
        for name in ("chunks.jsonl", "manifest.json"):
            (output / name).unlink(missing_ok=True)

    try:
        source_urls = load_source_urls(args.sources) if args.sources else {}
        chunks, documents = build_index_from_docs(
            args.docs,
            source_urls=source_urls,
            max_tokens=args.max_tokens,
            overlap=args.overlap,
        )
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    if not chunks:
        print("ERROR: no chunks produced. Check input files.")
        return 1

    manifest = build_manifest(
        documents,
        chunks,
        max_tokens=args.max_tokens,
        overlap=args.overlap,
    )
    save_index(chunks, output, manifest)

    print(f"Documents: {len(documents)}")
    for document in documents:
        print(
            f"  - {document['doc_id']} "
            f"(pages={document['pages']}, version={document['version']})"
        )
    print(f"Chunks: {len(chunks)}")
    print(f"Index: {output}")
    print(f"Manifest: {output / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
