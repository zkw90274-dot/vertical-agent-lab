"""Week 5 reference implementation: Datasheet ingestion + hybrid retrieval.

Design notes:
- PDF parsing uses PyMuPDF (optional dependency). Text/Markdown files are also
  supported so the sample dataset runs offline.
- BM25 is implemented locally to avoid extra dependencies.
- The default embedder is a deterministic hashing embedder, NOT a semantic
  model. It exists so the hybrid-retrieval plumbing can run offline. Replace it
  with a real embedding model/API for production.
- Retrieval is two-stage: hybrid recall (BM25 + cosine) -> light rerank.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*|[一-鿿]")
PAGE_RE = re.compile(r"^---\s*PAGE\s+(\d+)\s*---$", re.IGNORECASE)
HEADING_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*[.)]?\s+)?[A-Z][A-Za-z0-9 /&()+-]{2,80}$"
)


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:40] or "general"


def _minmax(values: list[float]) -> list[float]:
    if not values:
        return []
    low, high = min(values), max(values)
    if high <= low:
        return [0.0 for _ in values]
    return [(value - low) / (high - low) for value in values]


@dataclass
class Page:
    doc_id: str
    title: str
    page: int
    text: str
    source: str
    version: str


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    page: int
    section: str
    text: str
    source: str
    version: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Chunk":
        return cls(**data)


@dataclass
class SearchHit:
    chunk: Chunk
    score: float
    bm25: float
    cosine: float


def extract_version(path: Path) -> str:
    match = re.search(r"[vV](\d+(?:\.\d+)*)", path.stem)
    return f"v{match.group(1)}" if match else "unknown"


def _is_heading(line: str) -> bool:
    if not line or len(line) > 80 or line.endswith("."):
        return False
    if not HEADING_RE.match(line):
        return False
    return bool(re.match(r"^\d", line)) or line.isupper() or line.istitle()


def split_sections(text: str) -> list[tuple[str, str]]:
    """Split page text into (section, text) segments."""
    sections: list[tuple[str, str]] = []
    current = "General"
    buffer: list[str] = []

    for line in text.splitlines():
        stripped = line.strip()
        if _is_heading(stripped):
            if buffer:
                body = "\n".join(buffer).strip()
                if body:
                    sections.append((current, body))
            current = stripped
            buffer = []
            continue
        buffer.append(line)

    if buffer:
        body = "\n".join(buffer).strip()
        if body:
            sections.append((current, body))
    return sections


def chunk_text(
    text: str,
    max_tokens: int = 500,
    overlap: int = 70,
) -> list[str]:
    """Chunk by whitespace-delimited tokens (a practical approximation).

    For real token counting, replace this with the model tokenizer.
    """
    if max_tokens < 1:
        raise ValueError("max_tokens must be >= 1")
    if overlap < 0 or overlap >= max_tokens:
        raise ValueError("overlap must be >= 0 and < max_tokens")

    words = text.split()
    if not words:
        return []

    step = max_tokens - overlap
    chunks: list[str] = []
    for start in range(0, len(words), step):
        window = words[start : start + max_tokens]
        if not window:
            break
        chunks.append(" ".join(window))
        if start + max_tokens >= len(words):
            break
    return chunks


def parse_text_file(path: Path, source: str) -> list[Page]:
    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    pages: list[tuple[int, str]] = []
    current_page = 1
    buffer: list[str] = []

    for line in lines:
        match = PAGE_RE.match(line.strip())
        if match:
            if buffer:
                pages.append((current_page, "\n".join(buffer).strip()))
            current_page = int(match.group(1))
            buffer = []
            continue
        buffer.append(line)

    if buffer:
        pages.append((current_page, "\n".join(buffer).strip()))

    if not pages:
        pages = [(1, raw.strip())]

    doc_id = path.stem
    title = path.stem
    version = extract_version(path)
    return [
        Page(
            doc_id=doc_id,
            title=title,
            page=page,
            text=text,
            source=source,
            version=version,
        )
        for page, text in pages
        if text
    ]


def _pdf_page_text(page: Any) -> str:
    text = page.get_text("text") or ""
    if hasattr(page, "find_tables"):
        try:
            finder = page.find_tables()
            for table in finder.tables:
                rows = table.extract()
                if not rows:
                    continue
                text += "\n[TABLE]\n"
                text += "\n".join(
                    " | ".join("" if cell is None else str(cell) for cell in row)
                    for row in rows
                )
        except Exception:  # noqa: BLE001 - table extraction is best effort
            pass
    return text


def parse_pdf_file(path: Path, source: str) -> list[Page]:
    try:
        import fitz  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "PyMuPDF is required for PDF parsing. "
            "Install it with: pip install pymupdf"
        ) from exc

    document = fitz.open(path)
    try:
        metadata = document.metadata or {}
        title = metadata.get("title") or path.stem
        version = extract_version(path)
        pages: list[Page] = []
        for index, page in enumerate(document, start=1):
            text = _pdf_page_text(page)
            if text.strip():
                pages.append(
                    Page(
                        doc_id=path.stem,
                        title=title,
                        page=index,
                        text=text,
                        source=source,
                        version=version,
                    )
                )
        return pages
    finally:
        document.close()


def load_source_urls(path: str | Path | None) -> dict[str, str]:
    if not path:
        return {}
    return json.loads(Path(path).read_text(encoding="utf-8"))


def parse_document(
    path: Path,
    source_urls: dict[str, str] | None = None,
) -> list[Page]:
    sources = source_urls or {}
    source = sources.get(path.name) or sources.get(path.stem) or str(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return parse_pdf_file(path, source)
    if suffix in {".txt", ".md"}:
        return parse_text_file(path, source)
    return []


def build_chunks(
    pages: list[Page],
    max_tokens: int = 500,
    overlap: int = 70,
) -> list[Chunk]:
    chunks: list[Chunk] = []
    for page in pages:
        for section, body in split_sections(page.text):
            for index, text in enumerate(chunk_text(body, max_tokens, overlap)):
                # Drop title-only / near-empty fragments. They match the
                # document name but contain no answer.
                if len(text.split()) < 8:
                    continue
                chunks.append(
                    Chunk(
                        chunk_id=(
                            f"{page.doc_id}-p{page.page}-"
                            f"{_slug(section)}-c{index}"
                        ),
                        doc_id=page.doc_id,
                        title=page.title,
                        page=page.page,
                        section=section,
                        text=text,
                        source=page.source,
                        version=page.version,
                    )
                )
    return chunks


def collect_documents(docs_path: str | Path) -> list[Path]:
    path = Path(docs_path)
    if path.is_file():
        return [path]
    if not path.exists():
        raise FileNotFoundError(f"docs path not found: {path}")
    files: list[Path] = []
    for pattern in ("*.pdf", "*.txt", "*.md"):
        files.extend(sorted(path.rglob(pattern)))
    return files


def build_index_from_docs(
    docs_path: str | Path,
    source_urls: dict[str, str] | None = None,
    max_tokens: int = 500,
    overlap: int = 70,
) -> tuple[list[Chunk], list[dict[str, Any]]]:
    files = collect_documents(docs_path)
    if not files:
        raise FileNotFoundError(f"no .pdf/.txt/.md files under: {docs_path}")

    all_pages: list[Page] = []
    documents: list[dict[str, Any]] = []
    for file_path in files:
        pages = parse_document(file_path, source_urls)
        if not pages:
            continue
        all_pages.extend(pages)
        documents.append(
            {
                "doc_id": pages[0].doc_id,
                "title": pages[0].title,
                "source": pages[0].source,
                "version": pages[0].version,
                "pages": len(pages),
            }
        )

    chunks = build_chunks(all_pages, max_tokens=max_tokens, overlap=overlap)
    return chunks, documents


class BM25Index:
    """Small BM25 implementation (no external dependency)."""

    def __init__(
        self,
        documents: list[list[str]],
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.documents = documents
        self.k1 = k1
        self.b = b
        self.doc_len = [len(doc) for doc in documents]
        self.avgdl = (
            sum(self.doc_len) / len(self.doc_len) if self.doc_len else 0.0
        )
        self.term_freq = [Counter(doc) for doc in documents]
        self.doc_freq: Counter[str] = Counter()
        for doc in documents:
            self.doc_freq.update(set(doc))
        total = len(documents)
        self.idf = {
            term: math.log(1 + (total - freq + 0.5) / (freq + 0.5))
            for term, freq in self.doc_freq.items()
        }

    def scores(self, query_tokens: list[str]) -> list[float]:
        results: list[float] = []
        for index, frequencies in enumerate(self.term_freq):
            score = 0.0
            length = self.doc_len[index]
            for term in query_tokens:
                frequency = frequencies.get(term, 0)
                if frequency == 0:
                    continue
                denominator = frequency + self.k1 * (
                    1 - self.b + self.b * length / (self.avgdl or 1.0)
                )
                score += (
                    self.idf.get(term, 0.0)
                    * frequency
                    * (self.k1 + 1)
                    / (denominator or 1.0)
                )
            results.append(score)
        return results


class HashingEmbedder:
    """Deterministic offline placeholder embedder.

    This is NOT a semantic model. It hashes tokens into a fixed-size vector so
    the retrieval plumbing can be exercised without network calls. Replace it
    with a real embedding model for production.
    """

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        for token in tokenize(text):
            digest = hashlib.md5(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]

    @staticmethod
    def cosine(left: list[float], right: list[float]) -> float:
        return sum(a * b for a, b in zip(left, right))


class HybridIndex:
    def __init__(
        self,
        chunks: list[Chunk],
        embedder: HashingEmbedder | None = None,
    ) -> None:
        self.chunks = chunks
        self.embedder = embedder or HashingEmbedder()
        # Include title + section in the searchable text so every chunk can
        # match a document-level query such as "STM32F103 ADC".
        self.index_texts = [
            f"{chunk.title} {chunk.section} {chunk.text}"
            for chunk in chunks
        ]
        self.tokens = [tokenize(text) for text in self.index_texts]
        self.bm25 = BM25Index(self.tokens)
        self.vectors = [
            self.embedder.embed(text) for text in self.index_texts
        ]

    def search(
        self,
        query: str,
        recall_k: int = 20,
        top_k: int = 5,
    ) -> list[SearchHit]:
        query_tokens = tokenize(query)
        if not query_tokens or not self.chunks:
            return []

        bm25_scores = self.bm25.scores(query_tokens)
        query_vector = self.embedder.embed(query)
        cosine_scores = [
            self.embedder.cosine(query_vector, vector)
            for vector in self.vectors
        ]

        bm25_norm = _minmax(bm25_scores)
        cosine_norm = _minmax(cosine_scores)
        hybrid = [
            0.65 * bm25 + 0.35 * cosine
            for bm25, cosine in zip(bm25_norm, cosine_norm)
        ]

        recall_count = min(max(recall_k, top_k), len(self.chunks))
        recall = sorted(
            range(len(hybrid)),
            key=lambda index: hybrid[index],
            reverse=True,
        )[:recall_count]

        query_set = set(query_tokens)
        reranked: list[tuple[float, int]] = []
        for index in recall:
            coverage = (
                len(query_set & set(self.tokens[index])) / len(query_set)
                if query_set
                else 0.0
            )
            score = 0.8 * hybrid[index] + 0.2 * coverage
            reranked.append((score, index))
        reranked.sort(reverse=True)

        hits: list[SearchHit] = []
        for score, index in reranked[:top_k]:
            hits.append(
                SearchHit(
                    chunk=self.chunks[index],
                    score=score,
                    bm25=bm25_scores[index],
                    cosine=cosine_scores[index],
                )
            )
        return hits


def save_index(
    chunks: list[Chunk],
    out_dir: str | Path,
    manifest: dict[str, Any],
) -> None:
    output = Path(out_dir)
    output.mkdir(parents=True, exist_ok=True)
    with (output / "chunks.jsonl").open("w", encoding="utf-8") as handle:
        for chunk in chunks:
            handle.write(
                json.dumps(chunk.to_dict(), ensure_ascii=False) + "\n"
            )
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_chunks(index_dir: str | Path) -> list[Chunk]:
    path = Path(index_dir) / "chunks.jsonl"
    if not path.exists():
        raise FileNotFoundError(
            f"index not found: {path}. Run: python week05/ingest.py"
        )
    chunks: list[Chunk] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            chunks.append(Chunk.from_dict(json.loads(line)))
    return chunks


def load_index(index_dir: str | Path) -> HybridIndex:
    return HybridIndex(load_chunks(index_dir))


def build_manifest(
    documents: list[dict[str, Any]],
    chunks: list[Chunk],
    max_tokens: int,
    overlap: int,
) -> dict[str, Any]:
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "documents": documents,
        "chunk_count": len(chunks),
        "max_tokens": max_tokens,
        "overlap": overlap,
        "embedder": "hashing-256 (offline placeholder)",
    }


def citation(chunk: Chunk) -> str:
    section = (
        f" §{chunk.section}"
        if chunk.section and chunk.section != "General"
        else ""
    )
    return f"[{chunk.title} p.{chunk.page}{section}]"
