"""Reproducibly build the 120-question benchmark: LLM drafts + machine validation.

Workflow:
    1. deterministically pick evidence chunks from the built index
       (50 simple / 20 multi_hop / 20 table_timing across the 30 docs;
        30 unanswerable: 20 out-of-corpus devices + 10 absent-attribute templates)
    2. ask the local Ant model (shared.llm) to draft a question + verbatim quote
       + expected keywords from each chunk (2 chunks for multi-hop)
    3. machine-verify: quote must be an exact substring of the cited page text,
       keywords must be grounded in the quote and absent from the question,
       schema / quotas / duplicates checked by verify_questions.validate_questions
    4. write questions.jsonl + questions_provenance.json

Honesty note: questions are AI-drafted and machine-verified; they were NOT
manually reviewed item by item (a spot check was done by the author).

Run:
    python real_datasheet_qa/build_questions.py
    python real_datasheet_qa/build_questions.py --model <model-id> --seed 20261220
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.ask import parse_json_payload  # noqa: E402
from real_datasheet_qa.common import (  # noqa: E402
    DEFAULT_INDEX_DIR,
    DEFAULT_MANIFEST,
    PKG_DIR,
    load_manifest,
    locate_quote,
    match_text,
    squash,
    write_json,
    write_jsonl,
)
from real_datasheet_qa.eval import gateway_pricing  # noqa: E402
from real_datasheet_qa.retriever import DatasheetRetriever, tokenize  # noqa: E402
from real_datasheet_qa.verify_questions import (  # noqa: E402
    TYPE_QUOTAS,
    validate_questions,
)
from shared.config import load_settings  # noqa: E402
from shared.llm import LLMClient  # noqa: E402

DEFAULT_SEED = 20261220
MAX_ATTEMPTS_PER_CHUNK = 2
NEAR_DUP_JACCARD = 0.75

UNIT_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:V|mV|µV|uV|A|mA|µA|uA|nA|W|mW|MHz|kHz|Hz|GHz|°C|℃|ms|µs|us|ns|"
    r"Mbps|kbps|dB|dBm|mm|Ω|kΩ|ohm|pF|nF|µF|uF|F|mAh|bit|bits|LSB|%|ppm|cycles|s\b|V/µs)",
    re.I,
)
TIMING_RE = re.compile(
    r"(?i)(table\s+\d|timing|electrical characteristics|absolute maximum|switching|"
    r"clock|frequency|rise time|fall time|propagation|setup|hold|dead time|duty|cycle|"
    r"delay|start-?up|current consumption|quiescent|max\.?|min\.?|typ\.?|"
    r"时序|特性|电气参数|参数|频率|延迟|延时|时间|分辨率|精度|采样率|波特率|速率|上升|下降)"
)
TOC_MARKERS = ("....", "Table of Contents", "Revision history", "REVISION HISTORY")

CUE_TIMING = re.compile(
    r"(?i)(timing|时序|switching|电气特性|electrical characteristics|absolute maximum|"
    r"交流特性|直流特性|table\s+\d|表\s*\d|clock|频率|frequency|delay|延迟|rise|fall|"
    r"setup|hold|duty|cycle|baud|采样率|分辨率|误差|accuracy|tolerance)"
)

OUT_OF_CORPUS_ENTITIES = [
    "NE555", "LM358", "ADS1115", "TPS5430", "STM32F103", "ESP32-C6", "MCP2515",
    "BME680", "DRV8833", "SHT30", "MPU6050", "BMP390", "LM7805", "AMS1117",
    "WS2812B", "DS3231", "ESP8266", "LM2596", "HX711", "AD8232", "LM317",
    "TLV62569", "SSD1306", "BQ25895", "SX1278",
]

ABSENT_ATTRIBUTE_TEMPLATES = [
    ("{model} 在 1000 片批量采购时的含税单价是多少？", "单价"),
    ("{model} 的出厂单价（人民币/片）是多少？", "单价"),
    ("{model} 在授权代理商处的现货库存数量是多少？", "库存"),
    ("{model} 目前的市场现货库存有多少片？", "库存"),
    ("{model} 的标准交货周期是多少周？", "交期"),
    ("{model} 下单后的交货周期通常多久？", "交期"),
    ("{model} 在 1000 片时的批量报价是多少？", "报价"),
    ("{model} 的官方批量报价（美元）是多少？", "报价"),
    ("{model} 的批发价格表在哪里可以获取？", "批发"),
    ("{model} 的含税报价是如何计算的？", "含税"),
]
ABSENT_DEVICES = [
    "STM32WB", "MSPM0G3507", "BMI270", "LSM6DSR", "ICM-42688-P",
    "ES8316", "WM8978", "TPS62840", "TP4056", "CH340N",
]
ABSENT_ATTRIBUTE_TERMS = ["单价", "库存", "现货", "交期", "交货", "报价", "含税", "批发"]

# --------------------------------------------------------------------------- #
# Prompts
# --------------------------------------------------------------------------- #
SINGLE_PROMPT = """下面是从真实数据手册抽取的一个片段（doc={doc}, page={page}）：
<<<片段开始>>>
{text}
<<<片段结束>>>

请基于该片段设计 1 道{kind_cn}，要求：
- 用中文提问；保留器件型号、英文术语和数字原样（例如 "TP4056 的最大充电电流是多少？"）。
- 问题必须是一句完整、自然的疑问句（只含一个问号），像电子工程师的真实提问。
- 问题只问片段中明确写出的工程参数/规格/功能，答案是一个具体数值或事实；不要出是非题；不要询问 PDF 排版、OCR 识别、图表坐标轴标签等格式细节。
- 问题中应包含器件型号或关键英文术语，便于检索。
- 必须从片段中逐字复制一条连续原文作为 evidence quote（10~200 字符，不改写、不翻译、不加省略号、不改变大小写）。
- 给出 1~3 个 expected_keywords：简短、逐字出现在 quote 中的关键词或数值（如 "1000mA"、"3.3 V"、"-40 °C"），用于核对答案。
- 关键约束：expected_keywords 不得出现在问题文本中（问题不能泄露答案）。
- 只输出 JSON：{{"question": "...", "quote": "...", "keywords": ["..."]}}"""

MULTI_PROMPT = """下面有两段来自不同数据手册的片段：
[A] doc={doc_a}, page={page_a}
<<<片段A开始>>>
{text_a}
<<<片段A结束>>>

[B] doc={doc_b}, page={page_b}
<<<片段B开始>>>
{text_b}
<<<片段B结束>>>

请设计 1 道必须同时用到 A 和 B 两段信息才能回答的问题。
要求：
- 优先设计对比型问题：比较两个器件某一项同类工程参数（如工作电压、最大电流、频率、分辨率、接口速率、温度范围等），两个数值都必须能从各自片段中找到。
- 如果两段内容主题差异较大，就把问题写成对两者各自明确数值的联合提问，但每个数值都要有清晰限定条件。
- 用中文提问；保留器件型号、英文术语和数字原样。
- 问题必须是一句完整、自然的疑问句（只含一个问号）；不要询问 PDF 排版、OCR 识别、图表坐标轴标签等格式细节。
- 问题中应包含两个器件型号或关键英文术语，便于检索。
- quote_a 必须逐字来自片段 A，quote_b 必须逐字来自片段 B（各 10~200 字符，不改写、不加省略号）。
- 给出 2~4 个 expected_keywords：逐字出现在 quote_a 或 quote_b 中，且至少各有 1 个只出现在 quote_a / 只出现在 quote_b 中。
- 关键约束：expected_keywords 不得出现在问题文本中。
- 只输出 JSON：{{"question": "...", "quote_a": "...", "quote_b": "...", "keywords": ["..."]}}"""

ENTITY_PROMPT = """你正在为“电子元器件数据手册问答”评测集编写不可回答的问题。
已收录语料库只包含以下器件手册主题（不含 {entity}）：
{corpus_list}

请围绕器件 {entity} 设计 1 个电子工程师会问的、关于其具体参数或典型用法的问题。
约束：
- 用中文提问，问题中必须原样包含型号名 "{entity}"。
- 只输出 1 个疑问句（只含一个问号），不要给答案，不要包含第二个问句。
- 只输出 JSON：{{"question": "..."}}"""


def _question_mark_count(text: str) -> int:
    return text.count("?") + text.count("？")

KIND_CN = {
    "simple": "基础事实类问题（询问片段中的某个参数、功能或规格）",
    "table_timing": "表格参数/时序类问题（询问表格中的电气参数、极限值、时序、频率、时间等）",
}


# --------------------------------------------------------------------------- #
# Candidate selection
# --------------------------------------------------------------------------- #
def is_candidate(chunk: dict[str, Any]) -> bool:
    text = chunk["text"]
    if not (350 <= chunk["char_count"] <= 800):
        return False
    if any(marker in text for marker in TOC_MARKERS):
        return False
    if text.count("....") >= 2:
        return False
    if "All rights reserved" in text and len(UNIT_RE.findall(text)) < 2:
        return False
    return True


def _timing_bonus(chunk: dict[str, Any]) -> float:
    text = chunk["text"]
    bonus = 0.0
    for _ in range(min(len(CUE_TIMING.findall(text)), 6)):
        bonus += 3.0
    bonus += min(len(UNIT_RE.findall(text)), 8) * 0.8
    if "Table" in text or "表" in text:
        bonus += 2.0
    if 450 <= chunk["char_count"] <= 800:
        bonus += 1.0
    alpha_ratio = sum(1 for ch in text if ch.isalpha()) / max(1, len(text))
    if alpha_ratio < 0.25:
        bonus -= 5.0
    return bonus


def _simple_bonus(chunk: dict[str, Any]) -> float:
    text = chunk["text"]
    alpha_ratio = sum(1 for ch in text if ch.isalpha()) / max(1, len(text))
    penalty = 6.0 if alpha_ratio < 0.30 else 0.0
    return (
        min(len(UNIT_RE.findall(text)), 8) * 1.0
        + (2.0 if 450 <= chunk["char_count"] <= 800 else 0.0)
        + min(alpha_ratio, 0.7) * 4.0
        - penalty
    )


class ChunkPool:
    """Per-document ranked candidate chunks with global used-chunk/page tracking."""

    def __init__(
        self,
        chunks: list[dict[str, Any]],
        score_fn: Callable[[dict[str, Any]], float],
        used_chunks: set[str],
        used_pages: set[tuple[str, int]],
    ) -> None:
        self.used_chunks = used_chunks
        self.used_pages = used_pages
        self.by_doc: dict[str, list[dict[str, Any]]] = {}
        for chunk in chunks:
            if is_candidate(chunk):
                self.by_doc.setdefault(chunk["doc"], []).append(chunk)
        for doc, items in self.by_doc.items():
            items.sort(key=lambda c: (-score_fn(c), c["chunk_id"]))

    def take(self, doc: str, prefer_page_unused: bool = True) -> dict[str, Any] | None:
        items = self.by_doc.get(doc, [])
        if prefer_page_unused:
            for chunk in items:
                key = (chunk["doc"], int(chunk["page"]))
                if chunk["chunk_id"] not in self.used_chunks and key not in self.used_pages:
                    self.used_chunks.add(chunk["chunk_id"])
                    self.used_pages.add(key)
                    return chunk
        for chunk in items:
            if chunk["chunk_id"] not in self.used_chunks:
                self.used_chunks.add(chunk["chunk_id"])
                return chunk
        return None


def _question_tokens(text: str) -> set[str]:
    return set(tokenize(text))


def _near_duplicate(question: str, existing: list[dict[str, Any]]) -> bool:
    new_tokens = _question_tokens(question)
    norm = squash(question).lower()
    for item in existing:
        if squash(item["question"]).lower() == norm:
            return True
        other = _question_tokens(item["question"])
        if new_tokens and other:
            jac = len(new_tokens & other) / len(new_tokens | other)
            if jac >= NEAR_DUP_JACCARD:
                return True
    return False


# --------------------------------------------------------------------------- #
# Validation of drafts
# --------------------------------------------------------------------------- #
def _clean_keywords(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            continue
        kw = squash(item)
        if not kw or len(kw) > 60:
            continue
        key = kw.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(kw)
    return cleaned


def validate_single_draft(
    payload: dict[str, Any],
    doc: str,
    page: int,
    page_text: str,
    existing: list[dict[str, Any]],
    used_quotes: set[str],
) -> tuple[dict[str, Any] | None, list[str]]:
    reasons: list[str] = []
    question = payload.get("question")
    if not isinstance(question, str):
        return None, ["question not string"]
    question = squash(question)
    if not (8 <= len(question) <= 300):
        reasons.append("question length out of range")
    if _question_mark_count(question) > 1:
        reasons.append("question contains multiple question marks")
    quote_raw = payload.get("quote")
    exact = locate_quote(page_text, quote_raw) if isinstance(quote_raw, str) else None
    if exact is None:
        reasons.append("quote not found on cited page")
    elif not (10 <= len(exact) <= 300):
        reasons.append("quote length out of range")
    keywords = _clean_keywords(payload.get("keywords"))
    if not keywords:
        reasons.append("no valid keywords")
    if reasons:
        return None, reasons

    q_norm = match_text(question)
    quote_norm = match_text(exact)
    for kw in keywords:
        kw_norm = match_text(kw)
        if kw_norm not in quote_norm:
            reasons.append(f"keyword not grounded in quote: {kw!r}")
        if kw_norm in q_norm:
            reasons.append(f"keyword leaks into question: {kw!r}")
    if exact in used_quotes:
        reasons.append("quote reused")
    if _near_duplicate(question, existing):
        reasons.append("near-duplicate question")
    if reasons:
        return None, reasons

    return {
        "type": None,  # filled by caller
        "question": question,
        "expected_docs": [doc],
        "gold_pages": [{"doc": doc, "page": int(page)}],
        "gold_quotes": [{"doc": doc, "page": int(page), "quote": exact}],
        "expected_keywords": keywords,
        "should_refuse": False,
    }, []


def validate_multi_draft(
    payload: dict[str, Any],
    chunk_a: dict[str, Any],
    chunk_b: dict[str, Any],
    page_a: str,
    page_b: str,
    existing: list[dict[str, Any]],
    used_quotes: set[str],
) -> tuple[dict[str, Any] | None, list[str]]:
    reasons: list[str] = []
    question = payload.get("question")
    if not isinstance(question, str):
        return None, ["question not string"]
    question = squash(question)
    if not (8 <= len(question) <= 320):
        reasons.append("question length out of range")
    if _question_mark_count(question) > 1:
        reasons.append("question contains multiple question marks")
    qa_raw, qb_raw = payload.get("quote_a"), payload.get("quote_b")
    exact_a = locate_quote(page_a, qa_raw) if isinstance(qa_raw, str) else None
    exact_b = locate_quote(page_b, qb_raw) if isinstance(qb_raw, str) else None
    if exact_a is None:
        reasons.append("quote_a not found on page A")
    elif not (10 <= len(exact_a) <= 300):
        reasons.append("quote_a length out of range")
    if exact_b is None:
        reasons.append("quote_b not found on page B")
    elif not (10 <= len(exact_b) <= 300):
        reasons.append("quote_b length out of range")
    keywords = _clean_keywords(payload.get("keywords"))
    if len(keywords) < 2:
        reasons.append("need >=2 keywords")
    if reasons:
        return None, reasons

    q_norm = match_text(question)
    a_norm, b_norm = match_text(exact_a), match_text(exact_b)
    exclusive_a = exclusive_b = 0
    for kw in keywords:
        kw_norm = match_text(kw)
        in_a, in_b = kw_norm in a_norm, kw_norm in b_norm
        if not (in_a or in_b):
            reasons.append(f"keyword not grounded in either quote: {kw!r}")
        if kw_norm in q_norm:
            reasons.append(f"keyword leaks into question: {kw!r}")
        if in_a and not in_b:
            exclusive_a += 1
        if in_b and not in_a:
            exclusive_b += 1
    if exclusive_a < 1 or exclusive_b < 1:
        reasons.append("need >=1 keyword exclusive to each quote")
    if exact_a in used_quotes or exact_b in used_quotes:
        reasons.append("quote reused")
    if _near_duplicate(question, existing):
        reasons.append("near-duplicate question")
    if reasons:
        return None, reasons

    doc_a, doc_b = chunk_a["doc"], chunk_b["doc"]
    page_no_a, page_no_b = int(chunk_a["page"]), int(chunk_b["page"])
    expected_docs = [doc_a] + ([doc_b] if doc_b != doc_a else [])
    gold_pages = [{"doc": doc_a, "page": page_no_a}]
    if (doc_b, page_no_b) != (doc_a, page_no_a):
        gold_pages.append({"doc": doc_b, "page": page_no_b})
    return {
        "type": "multi_hop",
        "question": question,
        "expected_docs": expected_docs,
        "gold_pages": gold_pages,
        "gold_quotes": [
            {"doc": doc_a, "page": page_no_a, "quote": exact_a},
            {"doc": doc_b, "page": page_no_b, "quote": exact_b},
        ],
        "expected_keywords": keywords,
        "should_refuse": False,
    }, []


def validate_entity_question(
    question: str, entity: str, existing: list[dict[str, Any]]
) -> tuple[str | None, list[str]]:
    question = squash(question)
    reasons: list[str] = []
    if not (8 <= len(question) <= 200):
        reasons.append("question length out of range")
    if _question_mark_count(question) > 1:
        reasons.append("question contains multiple question marks")
    if entity.lower() not in question.lower():
        reasons.append("entity name missing from question")
    if _near_duplicate(question, existing):
        reasons.append("near-duplicate question")
    if reasons:
        return None, reasons
    return question, []


# --------------------------------------------------------------------------- #
# Main builder
# --------------------------------------------------------------------------- #
class Stats:
    def __init__(self) -> None:
        self.llm_calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.cost_usd = 0.0
        self.attempts = 0
        self.accepted = 0
        self.reject_reasons: dict[str, int] = {}
        self.fallbacks = 0

    def reject(self, reasons: list[str]) -> None:
        for r in reasons:
            key = r.split(":")[0]
            self.reject_reasons[key] = self.reject_reasons.get(key, 0) + 1

    def record_llm(self, result: Any) -> None:
        self.llm_calls += 1
        self.prompt_tokens += int(result.prompt_tokens)
        self.completion_tokens += int(result.completion_tokens)
        self.cost_usd += float(result.cost_usd)


def _call_json(
    client: LLMClient,
    model: str | None,
    messages: list[dict[str, str]],
    stats: Stats,
    temperature: float,
    max_tokens: int = 2500,
) -> dict[str, Any] | None:
    try:
        result = client.chat(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format={"type": "json_object"},
            model=model,
        )
        stats.record_llm(result)
        return parse_json_payload(result.content)
    except Exception:  # noqa: BLE001 - draft failure is retried / reported via stats
        return None


def _messages(user_content: str) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": "你是严谨的电子工程数据手册出题专家，只输出合法 JSON。",
        },
        {"role": "user", "content": user_content},
    ]


def generate_single_type(
    qtype: str,
    target: int,
    pool: ChunkPool,
    docs: list[str],
    pages: dict[tuple[str, int], str],
    client: LLMClient,
    model: str | None,
    stats: Stats,
    questions: list[dict[str, Any]],
    used_quotes: set[str],
    temperature: float,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    while len(results) < target:
        progress = False
        for doc in docs:
            if len(results) >= target:
                break
            for _ in range(2):
                chunk = pool.take(doc)
                if chunk is None:
                    break
                page_text = pages.get((doc, int(chunk["page"])), "")
                drafted = None
                for attempt in range(MAX_ATTEMPTS_PER_CHUNK):
                    stats.attempts += 1
                    prompt = SINGLE_PROMPT.format(
                        doc=doc, page=chunk["page"], text=chunk["text"], kind_cn=KIND_CN[qtype]
                    )
                    payload = _call_json(
                        client, model, _messages(prompt), stats, temperature=min(temperature + 0.2 * attempt, 1.0)
                    )
                    if payload is None:
                        stats.reject(["llm_call_or_json_failed"])
                        continue
                    item, reasons = validate_single_draft(
                        payload, doc, int(chunk["page"]), page_text, questions, used_quotes
                    )
                    if item is None:
                        stats.reject(reasons)
                        continue
                    item["type"] = qtype
                    drafted = item
                    break
                if drafted is not None:
                    results.append(drafted)
                    questions.append(drafted)
                    for gq in drafted["gold_quotes"]:
                        used_quotes.add(gq["quote"])
                    stats.accepted += 1
                    progress = True
                    break
        if not progress:
            raise RuntimeError(f"could not fill {qtype}: {len(results)}/{target}")
    return results


def _pair_order(docs: list[str]) -> list[tuple[str, str]]:
    n = len(docs)
    pairs: list[tuple[str, str]] = []
    seen: set[frozenset[str]] = set()
    for offset in (n // 2, 7, 11, 13, 17, 3, 5):
        for i in range(n):
            a, b = docs[i], docs[(i + offset) % n]
            if a == b:
                continue
            key = frozenset((a, b))
            if key in seen:
                continue
            seen.add(key)
            pairs.append((a, b))
    return pairs


def generate_multi_hop(
    target: int,
    pool: ChunkPool,
    docs: list[str],
    pages: dict[tuple[str, int], str],
    client: LLMClient,
    model: str | None,
    stats: Stats,
    questions: list[dict[str, Any]],
    used_quotes: set[str],
    temperature: float,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for doc_a, doc_b in _pair_order(docs):
        if len(results) >= target:
            break
        chunk_a = pool.take(doc_a)
        chunk_b = pool.take(doc_b)
        if chunk_a is None or chunk_b is None:
            continue
        page_a = pages.get((doc_a, int(chunk_a["page"])), "")
        page_b = pages.get((doc_b, int(chunk_b["page"])), "")
        drafted = None
        for attempt in range(MAX_ATTEMPTS_PER_CHUNK):
            stats.attempts += 1
            prompt = MULTI_PROMPT.format(
                doc_a=doc_a,
                page_a=chunk_a["page"],
                text_a=chunk_a["text"],
                doc_b=doc_b,
                page_b=chunk_b["page"],
                text_b=chunk_b["text"],
            )
            payload = _call_json(
                client, model, _messages(prompt), stats, temperature=min(temperature + 0.2 * attempt, 1.0)
            )
            if payload is None:
                stats.reject(["llm_call_or_json_failed"])
                continue
            item, reasons = validate_multi_draft(
                payload, chunk_a, chunk_b, page_a, page_b, questions, used_quotes
            )
            if item is None:
                stats.reject(reasons)
                continue
            drafted = item
            break
        if drafted is not None:
            results.append(drafted)
            questions.append(drafted)
            for gq in drafted["gold_quotes"]:
                used_quotes.add(gq["quote"])
            stats.accepted += 1
    if len(results) < target:
        raise RuntimeError(f"could not fill multi_hop: {len(results)}/{target}")
    return results


def _entity_absent(entity: str, corpus_lower: str) -> bool:
    pattern = r"(?<![a-z0-9])" + re.escape(entity.lower()) + r"(?![a-z0-9])"
    return re.search(pattern, corpus_lower) is None


def generate_unanswerable(
    target_entity: int,
    target_absent_attr: int,
    manifest: dict[str, Any],
    corpus_text: str,
    client: LLMClient,
    model: str | None,
    stats: Stats,
    questions: list[dict[str, Any]],
    temperature: float,
) -> list[dict[str, Any]]:
    corpus_lower = corpus_text.lower()
    results: list[dict[str, Any]] = []

    corpus_list = "\n".join(
        f"- {e['title']} ({e['filename']})" for e in manifest["selected"]
    )
    entities = [e for e in OUT_OF_CORPUS_ENTITIES if _entity_absent(e, corpus_lower)]
    for entity in entities:
        if len([r for r in results if r["_subtype"] == "entity"]) >= target_entity:
            break
        accepted_q: str | None = None
        for attempt in range(MAX_ATTEMPTS_PER_CHUNK):
            stats.attempts += 1
            prompt = ENTITY_PROMPT.format(entity=entity, corpus_list=corpus_list)
            payload = _call_json(client, model, _messages(prompt), stats, temperature=min(temperature + 0.2 * attempt, 1.0), max_tokens=1500)
            question = payload.get("question") if isinstance(payload, dict) else None
            if not isinstance(question, str):
                stats.reject(["llm_call_or_json_failed"])
                continue
            q, reasons = validate_entity_question(question, entity, questions)
            if q is None:
                stats.reject(reasons)
                continue
            if not _entity_absent(entity, corpus_lower):
                stats.reject(["entity_present_in_corpus"])
                continue
            # reject if the question mentions a corpus model plus another answerable angle? entity absence is decisive
            accepted_q = q
            break
        if accepted_q is None:
            accepted_q = f"{entity} 的典型工作电压范围和最大输出电流是多少？"
            stats.fallbacks += 1
        item = {
            "_subtype": "entity",
            "type": "unanswerable",
            "question": accepted_q,
            "expected_docs": [],
            "gold_pages": [],
            "gold_quotes": [],
            "expected_keywords": [],
            "should_refuse": True,
        }
        results.append(item)
        questions.append(item)
        stats.accepted += 1

    absent_terms = [t for t in ABSENT_ATTRIBUTE_TERMS if corpus_lower.count(t.lower()) == 0]
    templates = [(tpl, term) for tpl, term in ABSENT_ATTRIBUTE_TEMPLATES if term in absent_terms]
    for i in range(target_absent_attr):
        if not templates:
            raise RuntimeError("no absent-attribute templates available")
        tpl, term = templates[i % len(templates)]
        model_name = ABSENT_DEVICES[i % len(ABSENT_DEVICES)]
        question = tpl.format(model=model_name)
        if corpus_lower.count(term.lower()) != 0:
            raise RuntimeError(f"attribute term unexpectedly present in corpus: {term}")
        if _near_duplicate(question, questions):
            question = question.rstrip("？") + "（请给出数据手册出处）？"
        item = {
            "_subtype": "absent_attribute",
            "type": "unanswerable",
            "question": question,
            "expected_docs": [],
            "gold_pages": [],
            "gold_quotes": [],
            "expected_keywords": [],
            "should_refuse": True,
        }
        results.append(item)
        questions.append(item)
        stats.accepted += 1
    if len([r for r in results if r["_subtype"] == "entity"]) < target_entity:
        raise RuntimeError("not enough out-of-corpus entities")
    return results


def _strip_internal(item: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in item.items() if not k.startswith("_")}


def _ordered(item: dict[str, Any], qid: str) -> dict[str, Any]:
    return {
        "id": qid,
        "type": item["type"],
        "question": item["question"],
        "expected_docs": item["expected_docs"],
        "gold_pages": item["gold_pages"],
        "gold_quotes": item["gold_quotes"],
        "expected_keywords": item["expected_keywords"],
        "should_refuse": item["should_refuse"],
    }


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the 120-question EE-Datasheet-QA benchmark.")
    parser.add_argument("--index", default=str(DEFAULT_INDEX_DIR))
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--out", default=str(PKG_DIR / "questions.jsonl"))
    parser.add_argument("--provenance-out", default=str(PKG_DIR / "questions_provenance.json"))
    parser.add_argument("--model", default=None)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--temperature", type=float, default=0.2)
    args = parser.parse_args(list(argv) if argv is not None else None)

    started_at = datetime.now(timezone.utc)
    t0 = time.perf_counter()
    manifest = load_manifest(args.manifest)
    retriever = DatasheetRetriever(args.index)
    pages = retriever.pages
    corpus_text = "\n".join(pages.values())
    docs = [e["filename"] for e in manifest["selected"]]

    try:
        settings = load_settings()
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 2
    model = args.model or settings.model
    gw = gateway_pricing(settings, model)
    client = LLMClient(settings, price_overrides={model: gw} if gw else None)

    random.seed(args.seed)
    used_chunks: set[str] = set()
    used_pages: set[tuple[str, int]] = set()
    used_quotes: set[str] = set()
    stats = Stats()
    questions: list[dict[str, Any]] = []

    simple_pool = ChunkPool(retriever.chunks, _simple_bonus, used_chunks, used_pages)
    timing_pool = ChunkPool(retriever.chunks, _timing_bonus, used_chunks, used_pages)
    # filter timing candidates to chunks with table/timing cues when possible
    for doc, items in timing_pool.by_doc.items():
        cued = [c for c in items if CUE_TIMING.search(c["text"])]
        if len(cued) >= 1:
            timing_pool.by_doc[doc] = cued + [c for c in items if c not in cued]

    print(f"Generating simple ({TYPE_QUOTAS['simple']}) ...", flush=True)
    simple = generate_single_type(
        "simple", TYPE_QUOTAS["simple"], simple_pool, docs, pages, client, args.model, stats,
        questions, used_quotes, args.temperature,
    )
    print(f"  simple done: {len(simple)} (llm_calls={stats.llm_calls})", flush=True)

    print(f"Generating table_timing ({TYPE_QUOTAS['table_timing']}) ...", flush=True)
    timing = generate_single_type(
        "table_timing", TYPE_QUOTAS["table_timing"], timing_pool, docs, pages, client, args.model,
        stats, questions, used_quotes, args.temperature,
    )
    print(f"  table_timing done: {len(timing)} (llm_calls={stats.llm_calls})", flush=True)

    print(f"Generating multi_hop ({TYPE_QUOTAS['multi_hop']}) ...", flush=True)
    multi_pool = ChunkPool(retriever.chunks, _timing_bonus, used_chunks, used_pages)
    multi = generate_multi_hop(
        TYPE_QUOTAS["multi_hop"], multi_pool, docs, pages, client, args.model, stats,
        questions, used_quotes, args.temperature,
    )
    print(f"  multi_hop done: {len(multi)} (llm_calls={stats.llm_calls})", flush=True)

    print(f"Generating unanswerable ({TYPE_QUOTAS['unanswerable']}) ...", flush=True)
    unanswerable = generate_unanswerable(
        20, 10, manifest, corpus_text, client, args.model, stats, questions, args.temperature
    )
    print(f"  unanswerable done: {len(unanswerable)} (llm_calls={stats.llm_calls})", flush=True)

    ordered_items = simple + multi + timing + unanswerable
    final: list[dict[str, Any]] = []
    for i, item in enumerate(ordered_items, start=1):
        final.append(_ordered(item, f"q{i:03d}"))

    errors, warnings, vstats = validate_questions(final, manifest, pages)
    if errors:
        failed_path = Path(args.out).with_name("questions_draft_failed.jsonl")
        write_jsonl(failed_path, final)
        print(f"ERROR: generated questions failed validation ({len(errors)} errors); draft saved to {failed_path}")
        for err in errors[:20]:
            print(f"  - {err}")
        return 1

    write_jsonl(args.out, final)
    finished_at = datetime.now(timezone.utc)
    doc_counts: dict[str, int] = {}
    for item in final:
        for doc in item["expected_docs"]:
            doc_counts[doc] = doc_counts.get(doc, 0) + 1
    provenance = {
        "schema_version": "0.1",
        "built_at_utc": finished_at.isoformat(timespec="seconds"),
        "started_at_utc": started_at.isoformat(timespec="seconds"),
        "duration_s": round(time.perf_counter() - t0, 1),
        "model": model,
        "endpoint": "local Magpie gateway (OpenAI-compatible /chat/completions)",
        "seed": args.seed,
        "temperature": args.temperature,
        "generation_method": (
            "AI drafted from indexed chunks via local Ant model + machine verification "
            "(exact page-substring quotes, grounded keywords, keyword-not-in-question, "
            "schema, quotas, dedup). NOT manually reviewed item by item."
        ),
        "counts": {t: sum(1 for q in final if q["type"] == t) for t in TYPE_QUOTAS},
        "llm_calls": stats.llm_calls,
        "draft_attempts": stats.attempts,
        "accepted": stats.accepted,
        "fallback_questions": stats.fallbacks,
        "reject_reasons": stats.reject_reasons,
        "prompt_tokens": stats.prompt_tokens,
        "completion_tokens": stats.completion_tokens,
        "cost_usd": round(stats.cost_usd, 6),
        "pricing_usd_per_1m": {"input": gw[0], "output": gw[1]} if gw else None,
        "unanswerable_subtypes": {
            "out_of_corpus_entity": sum(1 for q in final if q["type"] == "unanswerable" and any(
                e.lower() in q["question"].lower() for e in OUT_OF_CORPUS_ENTITIES)),
            "absent_attribute_template": sum(1 for q in final if q["type"] == "unanswerable" and any(
                t in q["question"] for t in ABSENT_ATTRIBUTE_TERMS)),
        },
        "unanswerable_checks": {
            "entities_verified_absent_from_corpus": [
                e for e in OUT_OF_CORPUS_ENTITIES if _entity_absent(e, corpus_text.lower())
            ],
            "absent_attributes_verified_zero_occurrences": [
                t for t in ABSENT_ATTRIBUTE_TERMS if corpus_text.lower().count(t.lower()) == 0
            ],
        },
        "docs_covered_by_answerable_questions": doc_counts,
        "verification": {
            "errors": len(errors),
            "gold_quotes_total": vstats["gold_quotes_total"],
            "gold_quotes_substring_ok": vstats["gold_quotes_substring_ok"],
            "multi_hop_min_distinct_pages": vstats["multi_hop_min_distinct_pages"],
        },
        "honesty_note": "题库为 AI 起草 + 机器验证，未逐条人工复核；抽检结论见 README/report。",
    }
    write_json(args.provenance_out, provenance)
    print(
        f"Wrote {args.out} ({len(final)} questions) and {args.provenance_out}; "
        f"llm_calls={stats.llm_calls} cost_usd={stats.cost_usd:.4f} duration={provenance['duration_s']}s"
    )
    print(f"quota: {provenance['counts']}; docs covered: {len(doc_counts)}/30")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
