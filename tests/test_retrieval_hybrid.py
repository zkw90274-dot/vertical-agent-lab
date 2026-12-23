"""Offline tests for P2 hybrid retrieval (no network, no real index/secrets)."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa import common  # noqa: E402
from real_datasheet_qa.retrieval_hybrid import (  # noqa: E402
    DenseIndex,
    EmbeddingClient,
    EmbeddingError,
    EmbeddingResponse,
    HybridRetriever,
    _normalize_rows,
    embed_query,
    gold_quote_metrics,
    rrf_fuse,
)
from real_datasheet_qa.retriever import BM25Index  # noqa: E402
from shared.config import Settings  # noqa: E402


def _chunk(doc: str, page: int, index: int, text: str) -> dict:
    return {
        "chunk_id": f"{doc}::p{page}::c{index}",
        "doc": doc,
        "page": page,
        "chunk_index": index,
        "text": text,
    }


def _make_index(tmp_path: Path, chunks: list[dict]) -> Path:
    index_dir = tmp_path / "index"
    index_dir.mkdir(exist_ok=True)
    common.write_jsonl(index_dir / "chunks.jsonl", chunks)
    common.write_jsonl(index_dir / "pages.jsonl", [])
    bm25 = BM25Index.from_chunks(chunks)
    common.write_json(index_dir / "bm25.json", bm25.to_dict())
    common.write_json(index_dir / "index_meta.json", {"chunks": len(chunks)})
    return index_dir


def _make_manifest(tmp_path: Path, docs: list[tuple[str, str]]) -> Path:
    path = tmp_path / "manifest.json"
    path.write_text(
        json.dumps(
            {"selected": [{"filename": f, "title": t} for f, t in docs]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return path


class FakeEmbedClient:
    """Deterministic embeddings: vector chosen by first matching key."""

    def __init__(self, mapping: dict[str, list[float]], dim: int = 4) -> None:
        self.mapping = mapping
        self.dim = dim
        self.calls: list[list[str]] = []
        self.stats = {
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

    def _vector(self, text: str) -> list[float]:
        for key, vec in self.mapping.items():
            if key in text:
                return list(vec)
        # Deterministic fallback from a simple hash.
        base = (sum(ord(ch) for ch in text) % 5) + 1
        return [float(base + i) for i in range(self.dim)]

    def embed(self, texts: list[str]) -> EmbeddingResponse:
        self.calls.append(list(texts))
        self.stats["calls"] += 1
        self.stats["attempts"] += 1
        tokens = sum(len(t.split()) for t in texts)
        self.stats["prompt_tokens"] += tokens
        self.stats["total_tokens"] += tokens
        return EmbeddingResponse(
            vectors=[self._vector(t) for t in texts],
            prompt_tokens=tokens,
            total_tokens=tokens,
            latency_ms=0.1,
        )


class FailingAfterClient(FakeEmbedClient):
    def __init__(self, mapping: dict[str, list[float]], fail_on_call: int) -> None:
        super().__init__(mapping)
        self.fail_on_call = fail_on_call

    def embed(self, texts: list[str]) -> EmbeddingResponse:
        if len(self.calls) + 1 == self.fail_on_call:
            self.calls.append(list(texts))
            raise EmbeddingError("simulated batch failure", retryable=False)
        return super().embed(texts)


# --------------------------------------------------------------------------- #
# Embedding cache
# --------------------------------------------------------------------------- #
def test_dense_cache_build_load_and_resume(tmp_path: Path) -> None:
    texts = ["alpha one", "beta two", "gamma three", "delta four", "epsilon five"]
    chunks = [_chunk("a.pdf", 1, i, t) for i, t in enumerate(texts)]
    index_dir = _make_index(tmp_path, chunks)
    mapping = {"alpha": [1, 0, 0, 0], "beta": [0, 1, 0, 0], "gamma": [0, 0, 1, 0]}

    client = FakeEmbedClient(mapping, dim=4)
    dense = DenseIndex.build_or_load(
        index_dir, chunks, client, model="fake-model", batch_size=2, expected_dim=4
    )
    assert dense.n_chunks == 5 and dense.dim == 4
    assert dense.stats["cache_hit"] is False
    assert dense.stats["batches_total"] == 3
    assert dense.stats["remote_calls"] == 3
    assert dense.stats["prompt_tokens"] == sum(len(t.split()) for t in texts)
    assert [len(c) for c in client.calls] == [2, 2, 1]
    # Rows are unit-normalized and aligned with chunk order.
    norms = np.linalg.norm(dense.matrix, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-6)
    assert np.allclose(dense.matrix[0], [1, 0, 0, 0])

    # Cache hit: client must not be called.
    forbidden = FakeEmbedClient({}, dim=4)
    loaded = DenseIndex.build_or_load(
        index_dir, chunks, forbidden, model="fake-model", batch_size=2, expected_dim=4
    )
    assert forbidden.calls == []
    assert loaded.stats["cache_hit"] is True
    assert np.allclose(loaded.matrix, dense.matrix, atol=1e-6)

    # Resume: drop final cache, fail on the second batch; first partial is kept.
    emb_dir = index_dir / "embeddings"
    for p in emb_dir.glob("*.npy"):
        p.unlink()
    for p in emb_dir.glob("*.meta.json"):
        p.unlink()
    failing = FailingAfterClient(mapping, fail_on_call=2)
    with pytest.raises(EmbeddingError):
        DenseIndex.build_or_load(
            index_dir, chunks, failing, model="fake-model", batch_size=2, expected_dim=4
        )
    partials = list((emb_dir / "partials").glob("*.npy"))
    assert len(partials) == 1

    resumed = FakeEmbedClient(mapping, dim=4)
    rebuilt = DenseIndex.build_or_load(
        index_dir, chunks, resumed, model="fake-model", batch_size=2, expected_dim=4
    )
    assert rebuilt.stats["batches_from_partial"] == 1
    assert rebuilt.stats["batches_embedded"] == 2
    assert len(resumed.calls) == 2
    # First batch (alpha/beta) was not re-embedded.
    assert all("alpha" not in t and "beta" not in t for batch in resumed.calls for t in batch)
    assert np.allclose(rebuilt.matrix, dense.matrix, atol=1e-6)

    # Model mismatch invalidates cache.
    other = FakeEmbedClient(mapping, dim=4)
    other_dense = DenseIndex.build_or_load(
        index_dir, chunks, other, model="other-model", batch_size=2, expected_dim=4
    )
    assert other_dense.stats["cache_hit"] is False
    assert len(other.calls) == 3


def test_embedding_client_retries_with_mock_transport() -> None:
    import httpx

    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            {
                "path": request.url.path,
                "auth": request.headers.get("authorization"),
                "body": json.loads(request.content.decode("utf-8")),
            }
        )
        if len(seen) == 1:
            return httpx.Response(500, json={"error": "temporary"})
        return httpx.Response(
            200,
            json={
                "object": "list",
                "model": "fake-embed",
                "data": [
                    {"index": 1, "embedding": [0.0, 1.0]},
                    {"index": 0, "embedding": [1.0, 0.0]},
                ],
                "usage": {
                    "prompt_tokens": 7,
                    "total_tokens": 7,
                    "cost": 0,
                    "opencode": {"list_cost": 0.000001},
                },
            },
        )

    settings = Settings(
        base_url="http://gateway.test/v1",
        api_key="test-secret",
        model="answer-model",
        timeout_s=5.0,
    )
    client = EmbeddingClient(
        settings,
        model="fake-embed",
        max_retries=2,
        retry_base_s=0.0,
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _: None,
    )
    with client:
        response = client.embed(["first", "second"])
    assert response.vectors == [[1.0, 0.0], [0.0, 1.0]]
    assert response.prompt_tokens == 7
    assert math.isclose(response.list_cost, 0.000001)
    assert client.stats["attempts"] == 2
    assert client.stats["retries"] == 1
    assert client.stats["calls"] == 1
    assert seen[0]["path"] == "/v1/embeddings"
    assert seen[0]["auth"] == "Bearer test-secret"
    assert seen[0]["body"] == {"model": "fake-embed", "input": ["first", "second"]}

    # Non-retryable 400 fails immediately without another attempt.
    calls = {"n": 0}

    def bad_handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(400, json={"error": "bad request"})

    client2 = EmbeddingClient(
        settings,
        model="fake-embed",
        max_retries=3,
        retry_base_s=0.0,
        transport=httpx.MockTransport(bad_handler),
        sleep_fn=lambda _: None,
    )
    with client2, pytest.raises(EmbeddingError):
        client2.embed(["x"])
    assert calls["n"] == 1
    assert client2.stats["retries"] == 0


# --------------------------------------------------------------------------- #
# Page expansion
# --------------------------------------------------------------------------- #
def test_page_expansion_attaches_same_page_neighbors(tmp_path: Path) -> None:
    chunks = [
        _chunk("a.pdf", 1, 0, "intro token"),
        _chunk("a.pdf", 1, 1, "core voltage regulator token"),
        _chunk("a.pdf", 1, 2, "output 3.3V maximum 100mA"),
        _chunk("a.pdf", 2, 0, "single chunk page"),
        _chunk("b.pdf", 1, 0, "unrelated content"),
    ]
    index_dir = _make_index(tmp_path, chunks)
    manifest = _make_manifest(tmp_path, [("a.pdf", "DOCA123"), ("b.pdf", "DOCB456")])
    hybrid = HybridRetriever(index_dir, manifest)

    hits = hybrid.baseline("voltage regulator token", k=1)
    assert hits[0]["chunk_id"] == "a.pdf::p1::c1"
    expanded = hybrid.page_expansion("voltage regulator token", k=1)
    assert expanded[0]["chunk_id"] == hits[0]["chunk_id"]
    assert expanded[0]["doc"] == hits[0]["doc"]
    assert expanded[0]["page"] == hits[0]["page"]
    assert expanded[0]["text"] == hits[0]["text"]
    assert expanded[0]["seed_chunk_id"] == "a.pdf::p1::c1"
    assert expanded[0]["expanded_chunk_ids"] == [
        "a.pdf::p1::c0",
        "a.pdf::p1::c1",
        "a.pdf::p1::c2",
    ]
    assert "intro token" in expanded[0]["expanded_text"]
    assert "output 3.3V maximum 100mA" in expanded[0]["expanded_text"]
    assert "unrelated content" not in expanded[0]["expanded_text"]

    # Single-chunk page: no neighbors, expanded text equals the seed text.
    single = hybrid.page_expansion("single chunk page", k=1)
    assert single[0]["chunk_id"] == "a.pdf::p2::c0"
    assert single[0]["expanded_chunk_ids"] == ["a.pdf::p2::c0"]
    assert single[0]["expanded_text"] == single[0]["text"]

    # Secondary gold-quote coverage: quote sits in the adjacent chunk.
    item = {
        "gold_quotes": [{"doc": "a.pdf", "page": 1, "quote": "output 3.3V maximum 100mA"}]
    }
    seed_metrics = gold_quote_metrics(item, hits, text_field="text")
    expanded_metrics = gold_quote_metrics(item, expanded, text_field="expanded_text")
    assert seed_metrics["gold_quotes_covered@1"] == 0.0
    assert expanded_metrics["gold_quotes_covered@1"] == 1.0


# --------------------------------------------------------------------------- #
# RRF
# --------------------------------------------------------------------------- #
def test_rrf_fuse_math_and_tiebreak() -> None:
    fused = rrf_fuse([1, 2], [(2, 0.9), (3, 0.8)], rrf_k=60)
    order = [idx for idx, _, _ in fused]
    assert order == [2, 1, 3]
    scores = {idx: score for idx, score, _ in fused}
    assert math.isclose(scores[2], 1 / 62 + 1 / 61)
    assert math.isclose(scores[1], 1 / 61)
    assert math.isclose(scores[3], 1 / 62)

    # Equal RRF scores: higher dense cosine wins even though BM25 came first.
    tie = rrf_fuse([5], [(6, 0.7)], rrf_k=60)
    assert [idx for idx, _, _ in tie] == [6, 5]
    # BM25-only entries sort after dense-scored entries on equal RRF.
    tie2 = rrf_fuse([7, 8], [], rrf_k=60)
    assert [idx for idx, _, _ in tie2] == [7, 8]


def test_dense_routing_round_robin_and_rerank(tmp_path: Path) -> None:
    chunks = [
        _chunk("a.pdf", 1, 0, "doca alpha low"),
        _chunk("a.pdf", 1, 1, "doca beta mid"),
        _chunk("b.pdf", 1, 0, "docb gamma high"),
        _chunk("b.pdf", 1, 1, "docb delta mid2"),
        _chunk("c.pdf", 1, 0, "other noise"),
    ]
    index_dir = _make_index(tmp_path, chunks)
    manifest = _make_manifest(
        tmp_path,
        [("a.pdf", "DOCA123"), ("b.pdf", "DOCB456"), ("c.pdf", "DOCC789")],
    )
    # Query vector is [1, 0, 0, 0]; cosine equals the first component.
    raw = np.array(
        [
            [0.2, math.sqrt(1 - 0.04), 0, 0],
            [0.3, math.sqrt(1 - 0.09), 0, 0],
            [0.6, 0.8, 0, 0],
            [0.4, math.sqrt(1 - 0.16), 0, 0],
            [0.99, math.sqrt(1 - 0.99**2), 0, 0],  # unmatched doc c has the highest cosine
        ],
        dtype=np.float32,
    )
    matrix = _normalize_rows(raw)
    dense = DenseIndex([c["chunk_id"] for c in chunks], matrix, "fake", "sha", {})
    hybrid = HybridRetriever(index_dir, manifest, dense_index=dense)
    vec = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)

    # Routed dense ranking excludes unmatched doc c and round-robins a/b.
    routed = hybrid.dense_ranked(vec, depth=4, matched_docs=["a.pdf", "b.pdf"])
    assert all(chunks[idx]["doc"] in ("a.pdf", "b.pdf") for idx, _ in routed)
    assert [chunks[idx]["doc"] for idx, _ in routed] == ["b.pdf", "a.pdf", "b.pdf", "a.pdf"]
    assert routed[0][0] == 2  # b c0 cosine 0.6
    assert routed[1][0] == 1  # a c1 cosine 0.3

    # Unrouted dense ranking is global (doc c first).
    global_ranked = hybrid.dense_ranked(vec, depth=2, matched_docs=None)
    assert [idx for idx, _ in global_ranked] == [4, 2]

    # RRF with both docs mentioned: result never contains doc c, expansion attached.
    query = "DOCA123 DOCB456 which is faster"
    rrf_hits = hybrid.rrf(query, vec, k=5)
    assert rrf_hits
    assert all(h["doc"] in ("a.pdf", "b.pdf") for h in rrf_hits)
    assert all("seed_chunk_id" in h and "expanded_text" in h for h in rrf_hits)
    rrf_scores = [h["rrf_score"] for h in rrf_hits]
    assert rrf_scores == sorted(rrf_scores, reverse=True)

    # Rerank: make dense cosine prefer chunk 3 over the RRF leader.
    reranked = hybrid.rerank(query, vec, k=3)
    assert len(reranked) == 3
    cosines = [h["dense_cosine"] for h in reranked]
    assert cosines == sorted(cosines, reverse=True)
    assert reranked[0]["chunk_id"] == "b.pdf::p1::c0"
    assert reranked[0]["dense_cosine"] == pytest.approx(0.6)
    assert "rrf_score" in reranked[0]
    assert "expanded_text" in reranked[0]

    # embed_query normalizes and checks dimension.
    fake = FakeEmbedClient({"query": [3.0, 4.0, 0.0, 0.0]}, dim=4)
    qvec, resp = embed_query(fake, "query", expected_dim=4)
    assert np.allclose(qvec, [0.6, 0.8, 0.0, 0.0])
    assert resp.prompt_tokens == 1
    with pytest.raises(ValueError):
        embed_query(fake, "query", expected_dim=8)
