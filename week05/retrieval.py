"""Query the local hybrid index.

Run:
    python week05/retrieval.py "TPS54331 input voltage range"
    python week05/retrieval.py "UART TX RX" --top-k 3
    python week05/retrieval.py "STM32F103 ADC" --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from week05.rag import citation, load_index  # noqa: E402

DEFAULT_INDEX = ROOT / "week05" / "index"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Week 5 hybrid retrieval (reference implementation)."
    )
    parser.add_argument("query", nargs="*", help="search query")
    parser.add_argument("--index", default=str(DEFAULT_INDEX))
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--recall-k", type=int, default=20)
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    query = " ".join(args.query).strip()
    if not query:
        parser.print_help()
        return 2
    if args.top_k < 1 or args.recall_k < 1:
        print("ERROR: --top-k and --recall-k must be >= 1")
        return 1

    try:
        index = load_index(args.index)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        print("Hint: run python week05/ingest.py first.")
        return 1

    hits = index.search(query, recall_k=args.recall_k, top_k=args.top_k)
    if not hits:
        print("No results.")
        return 0

    if args.json:
        payload = [
            {
                "rank": rank,
                "score": round(hit.score, 6),
                "bm25": round(hit.bm25, 6),
                "cosine": round(hit.cosine, 6),
                "citation": citation(hit.chunk),
                "doc_id": hit.chunk.doc_id,
                "page": hit.chunk.page,
                "section": hit.chunk.section,
                "text": hit.chunk.text,
            }
            for rank, hit in enumerate(hits, start=1)
        ]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    for rank, hit in enumerate(hits, start=1):
        print(
            f"{rank}. score={hit.score:.4f} "
            f"{citation(hit.chunk)}"
        )
        snippet = hit.chunk.text.replace("\n", " ")[:240]
        print(f"   {snippet}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
