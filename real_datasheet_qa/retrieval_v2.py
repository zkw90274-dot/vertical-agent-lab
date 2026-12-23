"""N1-P1 deterministic multi-hop retrieval (clause split + glossary + page context).

See ``docs/literature/n1-preregistration-p1-multihop.md`` for the frozen design.
Reuses ``BM25Index`` / ``tokenize`` / ``match_query_docs`` from ``retriever.py``;
does not change ``retriever.py`` defaults. No LLM, no network, no PDF access.
"""

from __future__ import annotations

from typing import Any

from real_datasheet_qa.retriever import (
    DatasheetRetriever,
    match_query_docs,
    tokenize,
)

K = 5
MAX_ROUNDS = 2
SIBLING_CAP_PER_PAGE = 1
NUMERIC_TOKEN_WEIGHT = 2.0
UNIT_TOKEN_WEIGHT = 2.0
UNIT_TOKENS = frozenset(
    {
        "v", "a", "ma", "ua", "mv", "hz", "khz", "mhz", "ghz", "us", "ns", "ms",
        "s", "pf", "nf", "uf", "ohm", "db", "dbm", "c", "k", "g", "mw", "w",
    }
)

# Clause separators, longest first (Chinese punctuation, Latin punctuation, conjunctions).
CLAUSE_SEPARATORS = (
    "。", "；", ";", "？", "?", "，", ",", "而", "同时", "以及", "并且", "且",
)

# Frozen glossary: (Chinese key, English expansion). Order matters, matches §3.5.
GLOSSARY: list[tuple[str, str]] = [
    # R1 voltage / current / power
    ("供电电压", "supply voltage vdd"),
    ("供电范围", "supply range supply voltage"),
    ("输入电压", "input voltage vin"),
    ("输出电压", "output voltage vout"),
    ("电压范围", "voltage range"),
    ("电压", "voltage"),
    ("电流", "current"),
    ("静态电流", "quiescent current"),
    ("休眠电流", "shutdown current sleep current"),
    ("欠压锁定", "undervoltage lockout uvlo"),
    ("阈值", "threshold"),
    ("关断模式", "shutdown mode"),
    ("恢复", "recovers restarts"),
    ("工作模式", "operating mode"),
    ("模式", "mode"),
    ("功耗", "power consumption"),
    ("电源", "power supply"),
    # R2 timing / values / tables
    ("唤醒时间", "wakeup time"),
    ("唤醒", "wakeup"),
    ("延迟时间", "delay time"),
    ("延迟", "delay"),
    ("异步请求", "asynchronous request"),
    ("边沿", "edge"),
    ("时钟频率", "clock frequency fscl"),
    ("系统时钟", "system clock"),
    ("脉冲周期", "pulse period"),
    ("周期时间", "period time"),
    ("低电平", "low period"),
    ("高电平", "high period"),
    ("时序", "timing"),
    ("上升时间", "rise time"),
    ("下降时间", "fall time"),
    ("频率", "frequency"),
    ("最小值", "minimum min"),
    ("最大值", "maximum max"),
    ("典型值", "typical"),
    ("上限", "maximum limit"),
    ("默认值", "default value"),
    ("测试条件", "test conditions"),
    ("测试", "test"),
    ("条件", "conditions"),
    ("特性", "characteristics"),
    ("曲线", "curve"),
    ("性能", "performance"),
    ("精度", "accuracy"),
    ("灵敏度", "sensitivity"),
    ("增益", "gain"),
    ("步长", "step"),
    ("比较器", "comparator"),
    ("热阻", "thermal resistance"),
    ("结温", "junction temperature"),
    ("通道", "channel"),
    ("参考信号源", "reference"),
    ("输入阻抗", "input impedance"),
    ("等效电阻", "equivalent resistance"),
    ("阻抗", "impedance"),
    ("电阻", "resistance"),
    # R3 digital filter / audio / sensor / interface
    ("数字滤波器", "digital filter"),
    ("滤波器", "filter"),
    ("群延迟", "group delay"),
    ("容性负载", "capacitive load"),
    ("负载电容", "load capacitance load"),
    ("负载", "load"),
    ("差分", "differential"),
    ("模拟麦克风", "analog microphone mic"),
    ("麦克风输入", "microphone input mic input"),
    ("接收器", "receiver"),
    ("发送器", "transmitter"),
    ("发射器", "transmitter"),
    ("低功耗蓝牙", "bluetooth low energy ble"),
    ("相邻信道选择性", "adjacent channel selectivity"),
    ("信道", "channel"),
    ("应答", "acknowledge ack"),
    ("接收方", "receiver"),
    ("发送方", "transmitter"),
    ("上电复位", "power-on reset por"),
    ("待机模式", "standby mode"),
    ("等待模式", "standby suspend mode"),
    ("挂起模式", "suspend mode"),
    ("寄存器", "register"),
    ("校正", "correction"),
    ("软铁", "soft-iron"),
    ("硬铁", "hard-iron"),
    ("偏移", "offset"),
    ("补偿", "compensation"),
    ("高阻抗", "high impedance"),
    ("输出端", "output"),
    ("数据线", "sda data line"),
    ("输出负载", "output load"),
    ("波特率", "baud rate"),
    ("接口", "interface"),
    ("传输", "transfer"),
]


def split_clauses(question: str) -> list[str]:
    """Split a question on the frozen separators, keeping non-empty clause order."""
    parts = [question]
    for sep in CLAUSE_SEPARATORS:
        next_parts: list[str] = []
        for part in parts:
            next_parts.extend(part.split(sep))
        parts = next_parts
    return [p.strip() for p in parts if p.strip()]


def assign_clauses(
    question: str,
    matched_docs: list[str],
    doc_identifiers: dict[str, set[str]],
) -> dict[str, list[str]]:
    """Assign each clause to the matched doc(s) whose identifiers it mentions."""
    sub_table = {d: doc_identifiers.get(d, set()) for d in matched_docs}
    out: dict[str, list[str]] = {d: [] for d in matched_docs}
    for clause in split_clauses(question):
        mentioned = match_query_docs(clause, sub_table)
        if len(mentioned) == 1:
            out[mentioned[0]].append(clause)
        elif len(mentioned) >= 2:
            for d in mentioned:
                out[d].append(clause)
        else:
            if "前者" in clause and len(matched_docs) >= 1:
                out[matched_docs[0]].append(clause)
            elif "后者" in clause and len(matched_docs) >= 2:
                out[matched_docs[1]].append(clause)
    return out


def expand_glossary(text: str) -> str:
    """Append English expansions for glossary keys found in ``text`` (once per key)."""
    additions = [en for zh, en in GLOSSARY if zh in text]
    if not additions:
        return text
    return text + " " + " ".join(additions)


def strip_doc_identifiers(
    text: str, doc: str, doc_identifiers: dict[str, set[str]]
) -> str:
    """Remove tokens of ``text`` that belong to the doc's own identifiers."""
    ids = doc_identifiers.get(doc, set())
    if not ids:
        return text
    kept = [
        tok
        for tok in tokenize(text)
        if not (len(tok) >= 2 and (tok in ids or any(tok in ident for ident in ids)))
    ]
    return " ".join(kept)


def build_doc_query(
    doc: str,
    clauses: list[str],
    doc_identifiers: dict[str, set[str]],
) -> str:
    text = " ".join(clauses).strip()
    if not text:
        return ""
    cleaned = strip_doc_identifiers(expand_glossary(text), doc, doc_identifiers)
    if not tokenize(cleaned):
        return ""
    return cleaned


def _token_weight(token: str) -> float:
    if any(ch.isdigit() for ch in token):
        return NUMERIC_TOKEN_WEIGHT
    if token in UNIT_TOKENS:
        return UNIT_TOKEN_WEIGHT
    return 1.0


def doc_scores(retriever: DatasheetRetriever, query: str, doc: str) -> dict[int, float]:
    """Weighted BM25 restricted to chunks of ``doc`` (same k1/b/idf as the index)."""
    bm25 = retriever.bm25
    if bm25.n_docs == 0 or bm25.avgdl <= 0:
        return {}
    qtf: dict[str, float] = {}
    for tok in tokenize(query):
        qtf[tok] = qtf.get(tok, 0.0) + _token_weight(tok)
    k1, b = bm25.k1, bm25.b
    scores: dict[int, float] = {}
    for token, weight in qtf.items():
        plist = bm25.postings.get(token)
        if not plist:
            continue
        idf = bm25.idf(token)
        for idx, tf in plist.items():
            if retriever.chunks[idx]["doc"] != doc:
                continue
            dl = bm25.doc_lengths[idx]
            denom = tf + k1 * (1.0 - b + b * dl / bm25.avgdl)
            scores[idx] = scores.get(idx, 0.0) + weight * idf * (tf * (k1 + 1.0)) / denom
    return scores


def doc_ranked(
    retriever: DatasheetRetriever,
    question: str,
    doc: str,
    doc_identifiers: dict[str, set[str]],
) -> list[tuple[int, float]]:
    """Ranked (chunk_idx, score) for one doc, with at most one supplementary round."""
    clauses = assign_clauses(question, [doc], doc_identifiers).get(doc, [])
    query = build_doc_query(doc, clauses, doc_identifiers)
    if not query:
        query = strip_doc_identifiers(question, doc, doc_identifiers) or question
    scores = doc_scores(retriever, query, doc)
    if not scores and MAX_ROUNDS >= 2:
        full_q = strip_doc_identifiers(question, doc, doc_identifiers)
        if full_q and tokenize(full_q):
            scores = doc_scores(retriever, full_q, doc)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


def retrieve_multi_hop(
    retriever: DatasheetRetriever,
    question: str,
    k: int = K,
    matched: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Deterministic P1 retrieval for queries with >=2 matched documents."""
    if k <= 0:
        return []
    ids = retriever.doc_identifiers
    if matched is None:
        matched = match_query_docs(question, ids)
    if len(matched) < 2:
        return retriever.retrieve(question, k=k)

    per_doc: dict[str, list[tuple[int, float]]] = {}
    for doc in matched:
        ranked = doc_ranked(retriever, question, doc, ids)
        if ranked:
            per_doc[doc] = ranked
    if not per_doc:
        return retriever.retrieve(question, k=k)
    doc_order = sorted(per_doc, key=lambda d: (-per_doc[d][0][1], d))

    def page_of(idx: int) -> tuple[str, int]:
        c = retriever.chunks[idx]
        return (c["doc"], int(c["page"]))

    selected: list[tuple[int, float]] = []
    selected_set: set[int] = set()

    def take(idx: int, score: float) -> None:
        selected.append((idx, score))
        selected_set.add(idx)

    # Tier 1: best chunk of each doc's best page, one per doc round-robin.
    tier1_pages: list[tuple[str, int]] = []
    for doc in doc_order:
        if len(selected) >= k:
            break
        idx, score = per_doc[doc][0]
        take(idx, score)
        tier1_pages.append(page_of(idx))

    # Tier 2: at most one sibling chunk per selected page, round-robin across docs.
    sibling_added: dict[tuple[str, int], int] = {}
    while len(selected) < k:
        progressed = False
        for doc in doc_order:
            if len(selected) >= k:
                break
            ranked = per_doc[doc]
            for pg in tier1_pages:
                if pg[0] != doc:
                    continue
                if sibling_added.get(pg, 0) >= SIBLING_CAP_PER_PAGE:
                    continue
                for idx, score in ranked:
                    if page_of(idx) == pg and idx not in selected_set:
                        take(idx, score)
                        sibling_added[pg] = sibling_added.get(pg, 0) + 1
                        progressed = True
                        break
                if progressed:
                    break
            if progressed:
                break
        if not progressed:
            break

    # Tier 3: remaining chunks round-robin across docs.
    while len(selected) < k:
        progressed = False
        for doc in doc_order:
            if len(selected) >= k:
                break
            for idx, score in per_doc[doc]:
                if idx not in selected_set:
                    take(idx, score)
                    progressed = True
                    break
        if not progressed:
            break

    return [retriever._make_hit(idx, score) for idx, score in selected[:k]]


def retrieve_v2(
    retriever: DatasheetRetriever,
    question: str,
    k: int = K,
    matched: list[str] | None = None,
) -> list[dict[str, Any]]:
    """P1 retrieval entry point; falls back to baseline ``retrieve`` for |M|<2."""
    if k <= 0:
        return []
    if not isinstance(question, str):
        return []
    if not question.strip():
        return retriever.retrieve(question, k=k)
    if matched is None:
        matched = match_query_docs(question, retriever.doc_identifiers)
    if len(matched) < 2:
        return retriever.retrieve(question, k=k)
    return retrieve_multi_hop(retriever, question, k=k, matched=matched)
