"""Shared paths, text normalization and quote-location helpers for EE-Datasheet-QA.

All persisted derived artifacts live under ``index/real_datasheet/`` (gitignored).
The PDFs themselves never enter the repository; only metadata (manifest.json)
and short quotes (questions.jsonl / report.md) are committed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
PKG_DIR = Path(__file__).resolve().parent
DEFAULT_INDEX_DIR = ROOT / "index" / "real_datasheet"
DEFAULT_MANIFEST = PKG_DIR / "manifest.json"
DEFAULT_QUESTIONS = PKG_DIR / "questions.jsonl"

# Single source of truth for QA progress phases (shared by ask.py and desk.py).
PHASE_RETRIEVE = "retrieve"
PHASE_GENERATE = "generate"
PHASE_VERIFY = "verify"
PHASE_DONE = "done"
PHASES: tuple[tuple[str, str], ...] = (
    (PHASE_RETRIEVE, "检索"),
    (PHASE_GENERATE, "生成"),
    (PHASE_VERIFY, "校验"),
    (PHASE_DONE, "完成"),
)

_WS_RE = re.compile(r"\s+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")


def is_safe_pdf_filename(name: str) -> bool:
    """True for a single-level PDF filename with no separators or drive prefix."""
    text = str(name or "").strip()
    if not text or text != str(name) or text in (".", ".."):
        return False
    return not any(ch in text for ch in ("/", "\\", ":")) and Path(text).name == text


def normalize_page_text(text: str) -> str:
    """Normalize PyMuPDF page text deterministically.

    - unify newlines
    - strip trailing whitespace on each line
    - collapse 3+ consecutive newlines into one blank line
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = _BLANK_LINES_RE.sub("\n\n", text)
    return text.strip()


def squash(text: str) -> str:
    """Collapse all whitespace runs to single spaces and strip."""
    return _WS_RE.sub(" ", text).strip()


_MATCH_TRANSLATE = str.maketrans(
    {
        "Ω": "ω",
        "Ω": "ω",  # U+2126 OHM SIGN
        "µ": "u",
        "μ": "u",
        "℃": "°c",
        "–": "-",
        "—": "-",
        "‑": "-",
        "−": "-",
        "～": "~",
        "％": "%",
    }
)


def match_text(text: str) -> str:
    """Normalize text for keyword matching.

    Lowercases, unifies ohm/micro/degree/dash variants and removes all
    whitespace, so "80MHz" matches "80 MHz" and "18uA" matches "18 μA".
    """
    normalized = squash(text).lower().translate(_MATCH_TRANSLATE)
    return _WS_RE.sub("", normalized)


# Unicode compatibility normalization for quote location. Reuses _MATCH_TRANSLATE,
# plus explicit entries for U+2126 OHM SIGN (match_text relies on .lower() for it;
# the duplicate U+03A9 key above does not map it) and for ℃ as its case-faithful
# NFKC form "°C" (match_text lowercases first, so its "°c" entry assumes lowercase;
# locate_quote preserves letter case).
_QUOTE_TRANSLATE = {
    **_MATCH_TRANSLATE,
    ord("Ω"): "ω",  # OHM SIGN -> lowercase omega, same as U+03A9 entry
    ord("℃"): "°C",
}


def locate_quote(page_text: str, quote: str) -> str | None:
    """Locate ``quote`` inside ``page_text`` (whitespace- and compat-insensitive).

    Returns the exact substring of ``page_text`` that matches, or ``None``.
    Whitespace is ignored on both sides (newlines vs spaces vs no space), because
    PDF extraction and LLM output rarely agree on line breaks — especially for
    CJK text where a PDF line break introduces no space in the original phrasing.
    Both sides also get the same Unicode compatibility mapping as ``match_text``
    (Ω/Ω, µ/μ, ℃, dash variants, etc.), so an LLM-written U+03A9 Ω matches the
    U+2126 Ω in the extracted page. Letter case is otherwise preserved, and the
    returned slice is always taken from the original ``page_text``.
    """
    target = "".join(
        ch.translate(_QUOTE_TRANSLATE) for ch in quote if not ch.isspace()
    )
    if not target:
        return None
    chars: list[str] = []
    posmap: list[int] = []
    for i, ch in enumerate(page_text):
        if ch.isspace():
            continue
        for normalized_ch in ch.translate(_QUOTE_TRANSLATE):
            chars.append(normalized_ch)
            posmap.append(i)
    haystack = "".join(chars)
    idx = haystack.find(target)
    if idx < 0:
        return None
    return page_text[posmap[idx] : posmap[idx + len(target) - 1] + 1]


def load_manifest(path: str | Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with Path(path).open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_jsonl(path: str | Path, rows: Iterable[dict[str, Any]]) -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            count += 1
    return count


def write_json(path: str | Path, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
