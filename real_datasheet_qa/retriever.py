"""BM25 retriever over chunked real datasheets.

Tokenizer: lowercase ASCII alphanumeric runs (decimals kept, e.g. ``3.3``)
plus CJK character bigrams (single CJK char kept as unigram). No vector store.

Entity routing (N1-H3): document identifiers are extracted from the manifest
selected entries (filename stem + title); a query is matched to documents
whose identifiers appear in the normalized query or whose identifiers start
with a query token of length >= 6. Single-document queries are ranked by BM25
within that document; unmatched queries keep the global BM25 top-k.

Multi-document queries (>=2 matched docs) delegate to the P1 round-2
``retrieval_v3.retrieve_v3`` (baseline anchors + missing focused-page fill;
preregistered, gate passed 2026-12-24). The original H3 round-robin retrieval
is kept as ``_retrieve_baseline`` so the round-2 module and tests can refer
to it without recursion.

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

from real_datasheet_qa.common import (  # noqa: E402
    DEFAULT_INDEX_DIR,
    DEFAULT_MANIFEST,
    load_jsonl,
)

_TOKEN_RE = re.compile(
    r"[a-z0-9]+(?:\.[0-9]+)?|[㐀-䶿一-鿿豈-﫿]+"
)

_IDENTIFIER_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+#/_-]*")

DEFAULT_K1 = 1.5
DEFAULT_B = 0.75
MIN_IDENTIFIER_LEN = 4
MIN_PREFIX_TOKEN_LEN = 6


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


def normalize_entity_text(text: str) -> str:
    """Lowercase and keep only alphanumeric characters (``str.isalnum``)."""
    return "".join(ch for ch in text.lower() if ch.isalnum())


def extract_entity_tokens(text: str) -> list[str]:
    """Extract normalized identifier/query tokens with the identifier regex."""
    return [
        normalize_entity_text(m.group(0)) for m in _IDENTIFIER_TOKEN_RE.finditer(text)
    ]


def build_doc_identifiers(manifest_path: str | Path) -> dict[str, set[str]]:
    """Build ``{filename: identifiers}`` from manifest ``selected`` entries.

    Identifiers come from the filename stem and title tokens, normalized to
    lowercase alphanumerics and kept when length >= 4 with at least one digit
    and one letter. Returns ``{}`` when the manifest is missing or empty.
    """
    path = Path(manifest_path)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    selected = data.get("selected") if isinstance(data, dict) else None
    if not isinstance(selected, list):
        return {}
    table: dict[str, set[str]] = {}
    for item in selected:
        if not isinstance(item, dict):
            continue
        filename = item.get("filename")
        if not isinstance(filename, str) or not filename:
            continue
        tokens = extract_entity_tokens(Path(filename).stem) + extract_entity_tokens(
            str(item.get("title") or "")
        )
        identifiers = {
            token
            for token in tokens
            if len(token) >= MIN_IDENTIFIER_LEN
            and any(ch.isdigit() for ch in token)
            and any(ch.isalpha() for ch in token)
        }
        if identifiers:
            table[filename] = identifiers
    return table


def match_query_docs(query: str, doc_identifiers: dict[str, set[str]]) -> list[str]:
    """Return filenames whose identifiers are mentioned in ``query``.

    A document matches when (a) one of its identifiers is a substring of the
    normalized query, or (b) a query token of length >= 6 is a prefix of one
    of its identifiers. Result order follows the identifier table order.
    """
    q_norm = normalize_entity_text(query)
    long_tokens = [
        token
        for token in extract_entity_tokens(query)
        if len(token) >= MIN_PREFIX_TOKEN_LEN
    ]
    matched: list[str] = []
    for filename, identifiers in doc_identifiers.items():
        if any(ident in q_norm for ident in identifiers):
            matched.append(filename)
            continue
        if any(ident.startswith(token) for token in long_tokens for ident in identifiers):
            matched.append(filename)
    return matched


class DatasheetRetriever:
    """Loads the persisted index and answers top-k queries."""

    def __init__(
        self,
        index_dir: str | Path = DEFAULT_INDEX_DIR,
        manifest_path: str | Path = DEFAULT_MANIFEST,
    ) -> None:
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
        indexed_docs = {chunk.get("doc") for chunk in self.chunks}
        self.doc_identifiers: dict[str, set[str]] = {
            doc: identifiers
            for doc, identifiers in build_doc_identifiers(manifest_path).items()
            if doc in indexed_docs
        }

    def page_text(self, doc: str, page: int) -> str:
        return self.pages.get((doc, int(page)), "")

    def _make_hit(self, idx: int, score: float) -> dict[str, Any]:
        chunk = self.chunks[idx]
        return {
            "chunk_id": chunk["chunk_id"],
            "doc": chunk["doc"],
            "page": int(chunk["page"]),
            "score": round(float(score), 4),
            "text": chunk["text"],
            "citation": f"{chunk['doc']} p.{int(chunk['page'])}",
        }

    def _retrieve_baseline(self, query: str, k: int = 5) -> list[dict[str, Any]]:
        """H3 entity-routed BM25 retrieval (pre-round-2 baseline)."""
        if k <= 0:
            return []
        ranked = self.bm25.search(query, k=self.bm25.n_docs)
        if not ranked:
            return []
        matched = match_query_docs(query, self.doc_identifiers)
        if not matched:
            return [self._make_hit(idx, score) for idx, score in ranked[:k]]
        matched_set = set(matched)
        per_doc: dict[str, list[tuple[int, float]]] = {doc: [] for doc in matched}
        for idx, score in ranked:
            doc = self.chunks[idx]["doc"]
            if doc in matched_set and len(per_doc[doc]) < k:
                per_doc[doc].append((idx, score))
        if len(matched) == 1:
            doc = matched[0]
            return [self._make_hit(idx, score) for idx, score in per_doc[doc][:k]]
        ranked_lists = [(doc, hits) for doc, hits in per_doc.items() if hits]
        if not ranked_lists:
            return [self._make_hit(idx, score) for idx, score in ranked[:k]]
        ranked_lists.sort(key=lambda item: (-item[1][0][1], item[0]))
        selected: list[tuple[int, float]] = []
        depth = 0
        while len(selected) < k:
            progressed = False
            for _, doc_hits in ranked_lists:
                if depth < len(doc_hits):
                    selected.append(doc_hits[depth])
                    progressed = True
                    if len(selected) >= k:
                        break
            if not progressed:
                break
            depth += 1
        return [self._make_hit(idx, score) for idx, score in selected]

    def retrieve(self, query: str, k: int = 5) -> list[dict[str, Any]]:
        """Retrieve top-k; queries matching >=2 docs use round-2 retrieval_v3."""
        if k <= 0:
            return []
        if not isinstance(query, str) or not query.strip():
            return self._retrieve_baseline(query, k=k)
        matched = match_query_docs(query, self.doc_identifiers)
        if len(matched) >= 2:
            from real_datasheet_qa import retrieval_v3

            return retrieval_v3.retrieve_v3(self, query, k=k, matched=matched)
        return self._retrieve_baseline(query, k=k)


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
