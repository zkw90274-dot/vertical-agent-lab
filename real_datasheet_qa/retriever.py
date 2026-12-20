"""BM25 retriever over chunked real datasheets.

Tokenizer: lowercase ASCII alphanumeric runs (decimals kept, e.g. ``3.3``)
plus CJK character bigrams (single CJK char kept as unigram). No vector store.

Run:
    python real_datasheet_qa/retriever.py "STM32WB maximum CPU frequency" -k 5
    python real_datasheet_qa/retriever.py "TP4056 充电电流" --json
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.common import DEFAULT_INDEX_DIR, load_jsonl  # noqa: E402

_TOKEN_RE = re.compile(
    r"[a-z0-9]+(?:\.[0-9]+)?|[㐀-䶿一-鿿豈-﫿]+"
)

DEFAULT_K1 = 1.5
DEFAULT_B = 0.75


def tokenize(text: str) -> list[str]:
    """Tokenize mixed English/Chinese technical text."""
    tokens: list[str] = []
    for m in _TOKEN_RE.finditer(text.lower()):
        piece = m.group(0)
        if piece[0].isascii():
            tokens.append(piece)
        elif len(piece) == 1:
            tokens.append(piece)
        else:
            tokens.extend(piece[i : i + 2] for i in range(len(piece) - 1))
    return tokens


class BM25Index:
    """Okapi BM25 with an inverted index: token -> {chunk_idx: term_freq}."""

    def __init__(
        self,
        n_docs: int,
        avgdl: float,
        doc_lengths: list[int],
        postings: dict[str, dict[int, int]],
        k1: float = DEFAULT_K1,
        b: float = DEFAULT_B,
    ) -> None:
        self.n_docs = n_docs
        self.avgdl = avgdl
        self.doc_lengths = doc_lengths
        self.postings = postings
        self.k1 = k1
        self.b = b
        self._idf_cache: dict[str, float] = {}

    @classmethod
    def from_chunks(
        cls,
        chunks: list[dict[str, Any]],
        k1: float = DEFAULT_K1,
        b: float = DEFAULT_B,
    ) -> "BM25Index":
        postings: dict[str, dict[int, int]] = defaultdict(dict)
        doc_lengths: list[int] = []
        for idx, chunk in enumerate(chunks):
            tokens = tokenize(chunk["text"])
            doc_lengths.append(len(tokens))
            tf = Counter(tokens)
            for token, count in tf.items():
                postings[token][idx] = count
        n_docs = len(chunks)
        avgdl = (sum(doc_lengths) / n_docs) if n_docs else 0.0
        return cls(n_docs, avgdl, doc_lengths, dict(postings), k1=k1, b=b)

    def idf(self, token: str) -> float:
        cached = self._idf_cache.get(token)
        if cached is not None:
            return cached
        df = len(self.postings.get(token, ()))
        value = math.log(1.0 + (self.n_docs - df + 0.5) / (df + 0.5))
        self._idf_cache[token] = value
        return value

    def search(self, query: str, k: int = 5) -> list[tuple[int, float]]:
        """Return up to k (chunk_idx, score) pairs sorted by descending score."""
        if k <= 0 or self.n_docs == 0 or self.avgdl <= 0:
            return []
        qtf = Counter(tokenize(query))
        scores: dict[int, float] = defaultdict(float)
        k1, b = self.k1, self.b
        for token, qcount in qtf.items():
            plist = self.postings.get(token)
            if not plist:
                continue
            idf = self.idf(token)
            for idx, tf in plist.items():
                dl = self.doc_lengths[idx]
                denom = tf + k1 * (1.0 - b + b * dl / self.avgdl)
                scores[idx] += qcount * idf * (tf * (k1 + 1.0)) / denom
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        return ranked[:k]

    def to_dict(self) -> dict[str, Any]:
        return {
            "k1": self.k1,
            "b": self.b,
            "n_chunks": self.n_docs,
            "avgdl": round(self.avgdl, 4),
            "vocab_size": len(self.postings),
            "postings": {
                token: [[idx, tf] for idx, tf in sorted(postings.items())]
                for token, postings in self.postings.items()
            },
        }

    @classmethod
    def from_dict(
        cls, data: dict[str, Any], chunks: list[dict[str, Any]]
    ) -> "BM25Index":
        postings: dict[str, dict[int, int]] = {
            token: {int(idx): int(tf) for idx, tf in pairs}
            for token, pairs in data["postings"].items()
        }
        doc_lengths = [len(tokenize(c["text"])) for c in chunks]
        n_docs = len(chunks)
        avgdl = (sum(doc_lengths) / n_docs) if n_docs else 0.0
        return cls(
            n_docs,
            avgdl,
            doc_lengths,
            postings,
            k1=float(data.get("k1", DEFAULT_K1)),
            b=float(data.get("b", DEFAULT_B)),
        )


class DatasheetRetriever:
    """Loads the persisted index and answers top-k queries."""

    def __init__(self, index_dir: str | Path = DEFAULT_INDEX_DIR) -> None:
        self.index_dir = Path(index_dir)
        chunks_path = self.index_dir / "chunks.jsonl"
        if not chunks_path.is_file():
            raise FileNotFoundError(
                f"Index not found at {chunks_path}. Run real_datasheet_qa/ingest.py first."
            )
        self.chunks: list[dict[str, Any]] = load_jsonl(chunks_path)
        bm25_path = self.index_dir / "bm25.json"
        if bm25_path.is_file():
            bm25_data = json.loads(bm25_path.read_text(encoding="utf-8"))
            self.bm25 = BM25Index.from_dict(bm25_data, self.chunks)
        else:
            self.bm25 = BM25Index.from_chunks(self.chunks)
        self.pages: dict[tuple[str, int], str] = {}
        pages_path = self.index_dir / "pages.jsonl"
        if pages_path.is_file():
            for row in load_jsonl(pages_path):
                self.pages[(row["doc"], int(row["page"]))] = row["text"]
        meta_path = self.index_dir / "index_meta.json"
        self.meta: dict[str, Any] = (
            json.loads(meta_path.read_text(encoding="utf-8"))
            if meta_path.is_file()
            else {}
        )

    def page_text(self, doc: str, page: int) -> str:
        return self.pages.get((doc, int(page)), "")

    def retrieve(self, query: str, k: int = 5) -> list[dict[str, Any]]:
        hits: list[dict[str, Any]] = []
        for idx, score in self.bm25.search(query, k=k):
            chunk = self.chunks[idx]
            hits.append(
                {
                    "chunk_id": chunk["chunk_id"],
                    "doc": chunk["doc"],
                    "page": int(chunk["page"]),
                    "score": round(float(score), 4),
                    "text": chunk["text"],
                    "citation": f"{chunk['doc']} p.{int(chunk['page'])}",
                }
            )
        return hits


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BM25 retriever for EE-Datasheet-QA.")
    parser.add_argument("query", help="query text")
    parser.add_argument("-k", type=int, default=5, help="number of chunks to return")
    parser.add_argument("--index", default=str(DEFAULT_INDEX_DIR))
    parser.add_argument("--json", action="store_true", help="print raw JSON")
    args = parser.parse_args(list(argv) if argv is not None else None)

    retriever = DatasheetRetriever(args.index)
    hits = retriever.retrieve(args.query, k=args.k)
    if args.json:
        print(json.dumps(hits, ensure_ascii=False, indent=2))
        return 0
    if not hits:
        print("(no hits)")
        return 0
    for rank, hit in enumerate(hits, start=1):
        snippet = " ".join(hit["text"].split())[:160]
        print(f"{rank}. [{hit['citation']}] score={hit['score']:.3f} {hit['chunk_id']}")
        print(f"   {snippet}...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
