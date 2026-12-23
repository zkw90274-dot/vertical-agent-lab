"""Offline P2 retrieval ablation: page expansion, BM25+dense RRF, embedding rerank.

Read-only over the existing index and default retriever; does not change
default retrieval/QA behavior and never prints credentials.

Layers (preregistered in ``docs/literature/n1-preregistration-p2-hybrid.md``):
    L0 baseline          -> ``DatasheetRetriever.retrieve(q, k=5)``
    L1 + page expansion  -> same ranked hits, plus same-page adjacent chunks
                            attached as ``expanded_text`` / ``expanded_chunk_ids``
    L2 + RRF             -> BM25 (entity-routed) list fused with dense cosine
                            list via reciprocal rank fusion (k=60, depth=50)
    L3 + rerank          -> reorder L2 top-10 by query-chunk cosine similarity
                            (bi-encoder similarity, NOT a cross-encoder)

Run from repo root (builds/loads the chunk embedding cache):
    python real_datasheet_qa/retrieval_hybrid.py --build-index
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Protocol

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.common import (  # noqa: E402
    DEFAULT_INDEX_DIR,
    DEFAULT_MANIFEST,
    load_jsonl,
    match_text,
)
from real_datasheet_qa.retriever import (  # noqa: E402
    DatasheetRetriever,
    match_query_docs,
)
from shared.config import Settings, load_settings  # noqa: E402

EMBEDDING_MODEL = "opencode-go/qwen3-embedding-8b"
EMBEDDING_DIM = 4096
EMBEDDING_BATCH_SIZE = 64
EMBEDDING_MAX_RETRIES = 3
EMBEDDING_RETRY_BASE_S = 1.0
EMBEDDING_DTYPE = "float16"

RRF_K = 60
DEFAULT_RRF_DEPTH = 50
DEFAULT_RERANK_POOL = 10
LAYERS = (
    "L0_baseline",
    "L1_page_expansion",
    "L2_rrf",
    "L3_rerank",
)


class EmbeddingError(RuntimeError):
    """Raised when an embeddings request fails."""

    def __init__(self, message: str, status_code: int | None = None,
                 retryable: bool = False) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


@dataclass(frozen=True)
class EmbeddingResponse:
    vectors: list[list[float]]
    prompt_tokens: int = 0
    total_tokens: int = 0
    cost: float = 0.0
    list_cost: float = 0.0
    latency_ms: float = 0.0


class EmbeddingClientLike(Protocol):
    def embed(self, texts: list[str]) -> EmbeddingResponse: ...


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _extract_usage(usage: Any) -> tuple[int, int, float, float]:
    """Return (prompt_tokens, total_tokens, cost, list_cost) from a usage dict."""
    if not isinstance(usage, dict):
        return 0, 0, 0.0, 0.0
    prompt = int(usage.get("prompt_tokens") or 0)
    total = int(usage.get("total_tokens") or prompt)
    cost = float(usage["cost"]) if _is_number(usage.get("cost")) else 0.0
    nested = usage.get("opencode")
    list_cost = 0.0
    if isinstance(nested, dict) and _is_number(nested.get("list_cost")):
        list_cost = float(nested["list_cost"])
    return prompt, total, cost, list_cost


class EmbeddingClient:
    """Minimal OpenAI-compatible ``POST /embeddings`` client over Settings."""

    def __init__(
        self,
        settings: Settings,
        model: str = EMBEDDING_MODEL,
        *,
        timeout_s: float | None = None,
        max_retries: int = EMBEDDING_MAX_RETRIES,
        retry_base_s: float = EMBEDDING_RETRY_BASE_S,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self.model = model
        self._api_key = settings.api_key
        self._endpoint = settings.base_url.rstrip("/") + "/embeddings"
        self.max_retries = max(0, int(max_retries))
        self.retry_base_s = max(0.0, float(retry_base_s))
        self._sleep = sleep_fn or time.sleep
        self._client = httpx.Client(
            timeout=timeout_s if timeout_s is not None else float(settings.timeout_s),
            transport=transport,
        )
        self.stats: dict[str, Any] = {
            "calls": 0,
            "attempts": 0,
            "retries": 0,
            "failed_attempts": 0,
            "prompt_tokens": 0,
            "total_tokens": 0,
            "cost": 0.0,
            "list_cost": 0.0,
            "remote_ms": 0.0,
        }

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "EmbeddingClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def _post_once(self, texts: list[str]) -> tuple[list[list[float]], Any]:
        try:
            resp = self._client.post(
                self._endpoint,
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={"model": self.model, "input": list(texts)},
            )
        except httpx.HTTPError as exc:
            # Do not echo request headers or payload; only the error type.
            raise EmbeddingError(
                f"embeddings transport error: {type(exc).__name__}", retryable=True
            ) from None
        if resp.status_code >= 400:
            retryable = resp.status_code in (408, 409, 425, 429) or resp.status_code >= 500
            raise EmbeddingError(
                f"embeddings request failed: HTTP {resp.status_code}",
                status_code=resp.status_code,
                retryable=retryable,
            )
        try:
            payload = resp.json()
        except ValueError:
            raise EmbeddingError("embeddings response is not JSON", retryable=True) from None
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list) or len(data) != len(texts):
            raise EmbeddingError("embeddings response shape mismatch", retryable=True)
        if all(isinstance(d, dict) and isinstance(d.get("index"), int) for d in data):
            data = sorted(data, key=lambda d: d["index"])
        vectors: list[list[float]] = []
        dim: int | None = None
        for item in data:
            emb = item.get("embedding") if isinstance(item, dict) else None
            if not isinstance(emb, list) or not emb:
                raise EmbeddingError("embeddings response missing embedding", retryable=True)
            if dim is None:
                dim = len(emb)
            elif len(emb) != dim:
                raise EmbeddingError("embeddings response ragged dimensions", retryable=True)
            vectors.append(emb)
        usage = payload.get("usage") if isinstance(payload, dict) else None
        return vectors, usage

    def embed(self, texts: list[str]) -> EmbeddingResponse:
        if not texts:
            return EmbeddingResponse(vectors=[])
        last_exc: EmbeddingError | None = None
        for attempt in range(self.max_retries + 1):
            self.stats["attempts"] += 1
            started = time.perf_counter()
            try:
                vectors, usage = self._post_once(texts)
            except EmbeddingError as exc:
                self.stats["failed_attempts"] += 1
                last_exc = exc
                if not exc.retryable or attempt >= self.max_retries:
                    raise
                self.stats["retries"] += 1
                self._sleep(self.retry_base_s * (2 ** attempt))
                continue
            latency_ms = (time.perf_counter() - started) * 1000.0
            prompt, total, cost, list_cost = _extract_usage(usage)
            self.stats["calls"] += 1
            self.stats["prompt_tokens"] += prompt
            self.stats["total_tokens"] += total
            self.stats["cost"] += cost
            self.stats["list_cost"] += list_cost
            self.stats["remote_ms"] += latency_ms
            return EmbeddingResponse(
                vectors=vectors,
                prompt_tokens=prompt,
                total_tokens=total,
                cost=cost,
                list_cost=list_cost,
                latency_ms=latency_ms,
            )
        assert last_exc is not None  # pragma: no cover - loop always returns or raises
        raise last_exc


# --------------------------------------------------------------------------- #
# Dense index + on-disk cache
# --------------------------------------------------------------------------- #
def _normalize_rows(matrix: Any) -> np.ndarray:
    arr = np.asarray(matrix, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms = np.where(norms > 0, norms, 1.0)
    return (arr / norms).astype(np.float32)


def _model_slug(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model)


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    tmp = path.with_name(f"{path.name}.tmp{os.getpid()}")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def _save_npy_atomic(path: Path, arr: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp{os.getpid()}")
    with tmp.open("wb") as fh:
        np.save(fh, arr)
    os.replace(tmp, path)


def _cache_paths(embeddings_dir: Path, model: str, chunks_sha256: str) -> dict[str, Path]:
    slug = _model_slug(model)
    short = chunks_sha256[:16]
    return {
        "dir": embeddings_dir,
        "meta": embeddings_dir / f"{slug}.meta.json",
        "vectors": embeddings_dir / f"{slug}.{short}.f16.npy",
        "partial_dir": embeddings_dir / "partials",
    }


class DenseIndex:
    """Normalized chunk vectors aligned with ``chunks.jsonl`` order."""

    def __init__(
        self,
        chunk_ids: list[str],
        matrix: np.ndarray,
        model: str,
        chunks_sha256: str,
        stats: dict[str, Any] | None = None,
    ) -> None:
        self.chunk_ids = list(chunk_ids)
        self.matrix = np.ascontiguousarray(matrix, dtype=np.float32)
        self.model = model
        self.dim = int(self.matrix.shape[1]) if self.matrix.ndim == 2 else 0
        self.chunks_sha256 = chunks_sha256
        self.stats: dict[str, Any] = dict(stats or {})

    @property
    def n_chunks(self) -> int:
        return len(self.chunk_ids)

    @staticmethod
    def _load_cached(
        path: Path,
        chunk_ids: list[str],
        model: str,
        chunks_sha256: str,
    ) -> "DenseIndex | None":
        meta_path = path["meta"]
        vec_path = path["vectors"]
        if not meta_path.is_file() or not vec_path.is_file():
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        expected = {
            "model": model,
            "chunks_sha256": chunks_sha256,
            "count": len(chunk_ids),
            "dtype": EMBEDDING_DTYPE,
        }
        if any(meta.get(key) != value for key, value in expected.items()):
            return None
        dim = meta.get("dim")
        if not isinstance(dim, int) or dim <= 0:
            return None
        try:
            arr = np.load(vec_path)
        except (OSError, ValueError):
            return None
        if arr.dtype != np.float16 or arr.ndim != 2 or arr.shape != (len(chunk_ids), dim):
            return None
        matrix = _normalize_rows(arr.astype(np.float32))
        stats = {
            "cache_hit": True,
            "model": model,
            "dim": dim,
            "count": len(chunk_ids),
            "chunks_sha256": chunks_sha256,
            "remote_calls": 0,
            "attempts": 0,
            "retries": 0,
            "failed_attempts": 0,
            "prompt_tokens": 0,
            "total_tokens": 0,
            "cost": 0.0,
            "list_cost": 0.0,
            "build_wall_ms": 0.0,
            "cache_path": str(vec_path),
        }
        return DenseIndex(chunk_ids, matrix, model, chunks_sha256, stats=stats)

    @staticmethod
    def _load_partial(path: Path, rows: int, dim: int | None) -> np.ndarray | None:
        if not path.is_file():
            return None
        try:
            arr = np.load(path)
        except (OSError, ValueError):
            return None
        if arr.dtype != np.float16 or arr.ndim != 2 or arr.shape[0] != rows:
            return None
        if dim is not None and arr.shape[1] != dim:
            return None
        return arr

    @classmethod
    def build_or_load(
        cls,
        index_dir: str | Path,
        chunks: list[dict[str, Any]],
        embed_client: EmbeddingClientLike,
        *,
        model: str = EMBEDDING_MODEL,
        batch_size: int = EMBEDDING_BATCH_SIZE,
        expected_dim: int | None = None,
        log: Callable[[str], None] | None = None,
    ) -> "DenseIndex":
        index_dir = Path(index_dir)
        chunks_path = index_dir / "chunks.jsonl"
        if not chunks_path.is_file():
            raise FileNotFoundError(f"chunks.jsonl not found under {index_dir}")
        chunks_sha256 = _file_sha256(chunks_path)
        chunk_ids = [str(c["chunk_id"]) for c in chunks]
        embeddings_dir = index_dir / "embeddings"
        paths = _cache_paths(embeddings_dir, model, chunks_sha256)

        cached = cls._load_cached(paths, chunk_ids, model, chunks_sha256)
        if cached is not None:
            if expected_dim is not None and cached.dim != expected_dim:
                raise ValueError(
                    f"cached embedding dim {cached.dim} != expected {expected_dim}"
                )
            if log:
                log(f"[dense] cache hit: {cached.n_chunks} chunks, dim={cached.dim}")
            return cached

        started = time.perf_counter()
        base_stats = dict(getattr(embed_client, "stats", {}) or {})
        partial_dir = paths["partial_dir"]
        partial_dir.mkdir(parents=True, exist_ok=True)
        slug = _model_slug(model)
        short = chunks_sha256[:16]
        batch_size = max(1, int(batch_size))

        n = len(chunks)
        ranges = [(s, min(s + batch_size, n)) for s in range(0, n, batch_size)]
        batch_arrays: list[np.ndarray] = []
        dim = expected_dim
        remote_calls = 0
        batches_embedded = 0
        batches_partial = 0
        prompt_tokens = 0
        total_tokens = 0
        cost = 0.0
        list_cost = 0.0
        remote_ms = 0.0

        try:
            for start, end in ranges:
                rows = end - start
                partial_path = partial_dir / f"{slug}.{short}.b{start:05d}-{end:05d}.npy"
                arr = cls._load_partial(partial_path, rows, dim)
                if arr is not None:
                    batches_partial += 1
                    if dim is None:
                        dim = int(arr.shape[1])
                    batch_arrays.append(arr)
                    continue
                texts = [str(chunks[i].get("text", "")) for i in range(start, end)]
                response = embed_client.embed(texts)
                if len(response.vectors) != rows:
                    raise EmbeddingError(
                        f"embedding count mismatch for batch {start}-{end}: "
                        f"{len(response.vectors)} != {rows}",
                        retryable=False,
                    )
                normalized = _normalize_rows(response.vectors)
                if dim is None:
                    dim = int(normalized.shape[1])
                if normalized.shape[1] != dim:
                    raise EmbeddingError(
                        f"embedding dim mismatch: {normalized.shape[1]} != {dim}",
                        retryable=False,
                    )
                if expected_dim is not None and dim != expected_dim:
                    raise EmbeddingError(
                        f"embedding dim {dim} != expected {expected_dim}",
                        retryable=False,
                    )
                arr = normalized.astype(np.float16)
                _save_npy_atomic(partial_path, arr)
                batch_arrays.append(arr)
                batches_embedded += 1
                remote_calls += 1
                prompt_tokens += response.prompt_tokens
                total_tokens += response.total_tokens
                cost += response.cost
                list_cost += response.list_cost
                remote_ms += response.latency_ms
                if log:
                    log(
                        f"[dense] embedded batch {batches_embedded + batches_partial}"
                        f"/{len(ranges)} ({end}/{n} chunks)"
                    )
        except Exception:
            # Completed partial batches remain on disk for resume.
            raise

        if dim is None:
            raise EmbeddingError("no chunks to embed", retryable=False)
        stacked = np.concatenate(batch_arrays, axis=0)
        matrix = _normalize_rows(stacked.astype(np.float32))
        final_arr = matrix.astype(np.float16)
        _save_npy_atomic(paths["vectors"], final_arr)
        meta = {
            "model": model,
            "dim": int(dim),
            "count": n,
            "chunks_sha256": chunks_sha256,
            "dtype": EMBEDDING_DTYPE,
            "normalized": True,
            "batch_size": batch_size,
            "vectors_file": paths["vectors"].name,
        }
        _write_json_atomic(paths["meta"], meta)
        for stale in partial_dir.glob(f"{slug}.{short}.*.npy"):
            try:
                stale.unlink()
            except OSError:
                pass

        after_stats = dict(getattr(embed_client, "stats", {}) or {})
        stats = {
            "cache_hit": False,
            "model": model,
            "dim": int(dim),
            "count": n,
            "chunks_sha256": chunks_sha256,
            "batches_total": len(ranges),
            "batches_embedded": batches_embedded,
            "batches_from_partial": batches_partial,
            "remote_calls": remote_calls,
            "attempts": int(after_stats.get("attempts", 0)) - int(base_stats.get("attempts", 0)),
            "retries": int(after_stats.get("retries", 0)) - int(base_stats.get("retries", 0)),
            "failed_attempts": (
                int(after_stats.get("failed_attempts", 0))
                - int(base_stats.get("failed_attempts", 0))
            ),
            "prompt_tokens": prompt_tokens,
            "total_tokens": total_tokens,
            "cost": cost,
            "list_cost": list_cost,
            "remote_wall_ms": remote_ms,
            "build_wall_ms": (time.perf_counter() - started) * 1000.0,
            "cache_path": str(paths["vectors"]),
        }
        if log:
            log(
                f"[dense] built {n} chunks in {stats['build_wall_ms']/1000:.1f}s "
                f"(remote_calls={remote_calls}, retries={stats['retries']})"
            )
        return DenseIndex(chunk_ids, matrix, model, chunks_sha256, stats=stats)


# --------------------------------------------------------------------------- #
# Hybrid retrieval
# --------------------------------------------------------------------------- #
def rrf_fuse(
    bm25_indices: list[int],
    dense_list: list[tuple[int, float]],
    rrf_k: int = RRF_K,
) -> list[tuple[int, float, float | None]]:
    """Reciprocal rank fusion; returns (chunk_idx, rrf_score, dense_cosine)."""
    scores: dict[int, float] = defaultdict(float)
    dense_cos: dict[int, float] = {}
    for rank, idx in enumerate(bm25_indices, start=1):
        scores[idx] += 1.0 / (rrf_k + rank)
    for rank, (idx, cos) in enumerate(dense_list, start=1):
        scores[idx] += 1.0 / (rrf_k + rank)
        if idx not in dense_cos or cos > dense_cos[idx]:
            dense_cos[idx] = float(cos)
    order = sorted(
        scores.keys(),
        key=lambda i: (-scores[i], -dense_cos.get(i, float("-inf")), i),
    )
    return [(idx, scores[idx], dense_cos.get(idx)) for idx in order]


def gold_quote_metrics(
    item: dict[str, Any],
    hits: list[dict[str, Any]],
    text_field: str = "text",
    ks: tuple[int, ...] = (1, 5),
) -> dict[str, float] | None:
    """Secondary diagnostic: whether gold quotes are covered by top-k texts.

    Not part of ``eval.py`` scoring; both quotes must normalize-match.
    """
    quotes = [
        q["quote"]
        for q in (item.get("gold_quotes") or [])
        if isinstance(q, dict) and isinstance(q.get("quote"), str) and q["quote"].strip()
    ]
    if not quotes:
        return None
    out: dict[str, float] = {}
    for k in ks:
        pieces: list[str] = []
        for hit in hits[:k]:
            text = hit.get(text_field)
            if not isinstance(text, str):
                text = hit.get("text", "")
            pieces.append(str(text))
        haystack = match_text(" ".join(pieces))
        flags = [match_text(q) in haystack for q in quotes]
        out[f"gold_quotes_covered@{k}"] = 1.0 if all(flags) else 0.0
        out[f"gold_quotes_any@{k}"] = 1.0 if any(flags) else 0.0
    return out


def embed_query(
    embed_client: EmbeddingClientLike,
    query: str,
    expected_dim: int | None = None,
) -> tuple[np.ndarray, EmbeddingResponse]:
    """Embed one query and return a unit-normalized float32 vector."""
    response = embed_client.embed([query])
    matrix = _normalize_rows(response.vectors)
    vec = matrix[0]
    if expected_dim is not None and vec.shape[0] != expected_dim:
        raise ValueError(f"query embedding dim {vec.shape[0]} != expected {expected_dim}")
    return vec, response


class HybridRetriever:
    """Deterministic P2 ablation layers over the default retriever."""

    def __init__(
        self,
        index_dir: str | Path = DEFAULT_INDEX_DIR,
        manifest_path: str | Path = DEFAULT_MANIFEST,
        dense_index: DenseIndex | None = None,
    ) -> None:
        self.index_dir = Path(index_dir)
        self.base = DatasheetRetriever(index_dir, manifest_path)
        self.dense = dense_index
        chunks = self.base.chunks
        self._chunk_id_to_idx: dict[str, int] = {}
        self._doc_indices: dict[str, list[int]] = defaultdict(list)
        page_rows: dict[tuple[str, int], list[tuple[int, int]]] = defaultdict(list)
        for idx, chunk in enumerate(chunks):
            cid = str(chunk["chunk_id"])
            if cid in self._chunk_id_to_idx:
                raise ValueError(f"duplicate chunk_id: {cid}")
            self._chunk_id_to_idx[cid] = idx
            self._doc_indices[str(chunk["doc"])].append(idx)
            cidx = int(chunk.get("chunk_index", 0))
            page_rows[(str(chunk["doc"]), int(chunk["page"]))].append((cidx, idx))
        self._page_chunk_indices: dict[tuple[str, int], list[int]] = {
            key: [idx for _, idx in sorted(rows)]
            for key, rows in page_rows.items()
        }

    # -- L0 -----------------------------------------------------------------
    def baseline(self, query: str, k: int = 5) -> list[dict[str, Any]]:
        return self.base.retrieve(query, k=k)

    # -- L1 -----------------------------------------------------------------
    def _attach_expansion(self, hits: list[dict[str, Any]], k: int | None = None) -> list[dict[str, Any]]:
        limit = len(hits) if k is None else min(k, len(hits))
        out: list[dict[str, Any]] = []
        for hit in hits[:limit]:
            item = dict(hit)
            idx = self._chunk_id_to_idx.get(str(hit.get("chunk_id")))
            if idx is None:
                out.append(item)
                continue
            chunk = self.base.chunks[idx]
            key = (str(chunk["doc"]), int(chunk["page"]))
            page_idxs = self._page_chunk_indices.get(key, [idx])
            try:
                pos = page_idxs.index(idx)
            except ValueError:
                pos = 0
            positions = [pos]
            if pos - 1 >= 0:
                positions.append(pos - 1)
            if pos + 1 < len(page_idxs):
                positions.append(pos + 1)
            window = [page_idxs[p] for p in sorted(positions)]
            item["seed_chunk_id"] = str(hit.get("chunk_id"))
            item["expanded_chunk_ids"] = [
                str(self.base.chunks[i]["chunk_id"]) for i in window
            ]
            item["expanded_text"] = "\n\n".join(
                str(self.base.chunks[i].get("text", "")) for i in window
            )
            out.append(item)
        return out

    def page_expansion(self, query: str, k: int = 5) -> list[dict[str, Any]]:
        return self._attach_expansion(self.baseline(query, k=k), k=k)

    # -- Dense --------------------------------------------------------------
    def _require_dense(self) -> DenseIndex:
        if self.dense is None:
            raise RuntimeError("dense index is not loaded")
        return self.dense

    def _dense_scores(self, query_vec: Any) -> np.ndarray:
        dense = self._require_dense()
        vec = np.asarray(query_vec, dtype=np.float32).reshape(-1)
        if vec.shape[0] != dense.dim:
            raise ValueError(f"query vector dim {vec.shape[0]} != index dim {dense.dim}")
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec = vec / norm
        return dense.matrix @ vec

    def dense_ranked(
        self,
        query_vec: Any,
        depth: int = DEFAULT_RRF_DEPTH,
        matched_docs: list[str] | None = None,
    ) -> list[tuple[int, float]]:
        """Dense top-depth ranking with H3-style entity routing round-robin."""
        dense = self._require_dense()
        if depth <= 0 or dense.n_chunks == 0:
            return []
        scores = self._dense_scores(query_vec)
        if matched_docs:
            per_doc: list[tuple[float, str, list[tuple[int, float]]]] = []
            for doc in matched_docs:
                idxs = self._doc_indices.get(doc)
                if not idxs:
                    continue
                doc_scores = scores[idxs]
                order = np.argsort(-doc_scores, kind="stable")[:depth]
                ranked = [
                    (int(idxs[int(j)]), float(doc_scores[int(j)]))
                    for j in order
                ]
                if ranked:
                    per_doc.append((ranked[0][1], doc, ranked))
            if per_doc:
                per_doc.sort(key=lambda entry: (-entry[0], entry[1]))
                selected: list[tuple[int, float]] = []
                pos = 0
                while len(selected) < depth:
                    progressed = False
                    for _, _, ranked in per_doc:
                        if pos < len(ranked):
                            selected.append(ranked[pos])
                            progressed = True
                            if len(selected) >= depth:
                                break
                    if not progressed:
                        break
                    pos += 1
                return selected
        order = np.argsort(-scores, kind="stable")[:depth]
        return [(int(i), float(scores[int(i)])) for i in order]

    def _rrf_fused(
        self,
        query: str,
        query_vec: Any,
        depth: int = DEFAULT_RRF_DEPTH,
    ) -> list[tuple[int, float, float | None]]:
        bm25_hits = self.base.retrieve(query, k=depth)
        bm25_indices = [
            self._chunk_id_to_idx[str(hit["chunk_id"])] for hit in bm25_hits
        ]
        matched = match_query_docs(query, self.base.doc_identifiers)
        dense_list = self.dense_ranked(query_vec, depth=depth, matched_docs=matched or None)
        return rrf_fuse(bm25_indices, dense_list, rrf_k=RRF_K)

    def _fused_hit(
        self,
        idx: int,
        score: float,
        *,
        dense_cosine: float | None,
        rrf_score: float | None = None,
    ) -> dict[str, Any]:
        chunk = self.base.chunks[idx]
        hit: dict[str, Any] = {
            "chunk_id": chunk["chunk_id"],
            "doc": chunk["doc"],
            "page": int(chunk["page"]),
            "score": round(float(score), 6),
            "text": chunk["text"],
            "citation": f"{chunk['doc']} p.{int(chunk['page'])}",
        }
        if dense_cosine is not None:
            hit["dense_cosine"] = round(float(dense_cosine), 6)
        if rrf_score is not None:
            hit["rrf_score"] = round(float(rrf_score), 6)
        return hit

    # -- L2 -----------------------------------------------------------------
    def rrf(
        self,
        query: str,
        query_vec: Any,
        k: int = 5,
        depth: int = DEFAULT_RRF_DEPTH,
    ) -> list[dict[str, Any]]:
        fused = self._rrf_fused(query, query_vec, depth=depth)
        hits = [
            self._fused_hit(idx, score, dense_cosine=cos, rrf_score=score)
            for idx, score, cos in fused[:k]
        ]
        return self._attach_expansion(hits, k=k)

    # -- L3 -----------------------------------------------------------------
    def rerank(
        self,
        query: str,
        query_vec: Any,
        k: int = 5,
        depth: int = DEFAULT_RRF_DEPTH,
        pool: int = DEFAULT_RERANK_POOL,
    ) -> list[dict[str, Any]]:
        """Reorder L2 RRF top-``pool`` by query-chunk cosine similarity."""
        dense = self._require_dense()
        fused = self._rrf_fused(query, query_vec, depth=depth)
        candidates = fused[: max(0, pool)]
        if not candidates:
            return []
        candidate_idxs = [idx for idx, _, _ in candidates]
        vec = np.asarray(query_vec, dtype=np.float32).reshape(-1)
        if vec.shape[0] != dense.dim:
            raise ValueError(f"query vector dim {vec.shape[0]} != index dim {dense.dim}")
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec = vec / norm
        cosines = dense.matrix[candidate_idxs] @ vec
        order = sorted(
            range(len(candidates)),
            key=lambda pos: (-float(cosines[pos]), pos),
        )
        hits: list[dict[str, Any]] = []
        for pos in order[:k]:
            idx, rrf_score, _ = candidates[pos]
            hits.append(
                self._fused_hit(
                    idx,
                    float(cosines[pos]),
                    dense_cosine=float(cosines[pos]),
                    rrf_score=rrf_score,
                )
            )
        return self._attach_expansion(hits, k=k)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build/load the P2 chunk embedding cache (no secrets printed)."
    )
    parser.add_argument("--index", default=str(DEFAULT_INDEX_DIR))
    parser.add_argument("--model", default=EMBEDDING_MODEL)
    parser.add_argument("--batch-size", type=int, default=EMBEDDING_BATCH_SIZE)
    parser.add_argument("--build-index", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)

    index_dir = Path(args.index)
    chunks = load_jsonl(index_dir / "chunks.jsonl")
    if args.build_index:
        settings = load_settings()
        with EmbeddingClient(settings, model=args.model) as client:
            dense = DenseIndex.build_or_load(
                index_dir,
                chunks,
                client,
                model=args.model,
                batch_size=args.batch_size,
                expected_dim=EMBEDDING_DIM if args.model == EMBEDDING_MODEL else None,
                log=print,
            )
        print(json.dumps(dense.stats, ensure_ascii=False, indent=2))
    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
