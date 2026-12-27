"""Read-only consistency checks for the local datasheet knowledge base.

Checks the derived index in ``index/real_datasheet/`` against the committed
``manifest.json``: required files, row counts, document set, manifest SHA-256,
build timestamp, and (when a PDF source directory is available) source PDF
presence with an optional deep SHA-256 verification.

This module never writes to the index or PDFs and never prints file contents.

Run:
    python real_datasheet_qa/kb_check.py
    python real_datasheet_qa/kb_check.py --deep --pdf-dir <PDF_DIR>
    python real_datasheet_qa/kb_check.py --index index/real_datasheet --manifest real_datasheet_qa/manifest.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.common import (  # noqa: E402
    DEFAULT_INDEX_DIR,
    DEFAULT_MANIFEST,
    is_safe_pdf_filename,
)
from shared.config import read_env_file  # noqa: E402

REQUIRED_INDEX_FILES = ("index_meta.json", "pages.jsonl", "chunks.jsonl", "bm25.json")


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _check(name: str, status: str, detail: str) -> dict[str, str]:
    return {"name": name, "status": status, "detail": detail}


def _count_nonempty_lines(path: Path) -> int:
    with path.open("r", encoding="utf-8") as handle:
        return sum(1 for line in handle if line.strip())


def _sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _loads_json(text: str) -> Any:
    try:
        return json.loads(text)
    except RecursionError:
        raise ValueError("JSON nesting too deep") from None


def resolve_pdf_dir(explicit: str | Path | None = None) -> Path | None:
    """PDF directory from --pdf-dir, process env, or .env (never logged)."""
    raw = str(explicit or "").strip()
    if not raw:
        raw = os.getenv("DATASHEET_PDF_DIR", "").strip()
    if not raw:
        try:
            raw = str(read_env_file().get("DATASHEET_PDF_DIR", "") or "").strip()
        except Exception:  # noqa: BLE001 - optional hint only
            raw = ""
    return Path(raw).expanduser() if raw else None


def run_checks(
    index_path: str | Path = DEFAULT_INDEX_DIR,
    manifest_path: str | Path = DEFAULT_MANIFEST,
    pdf_dir: str | Path | None = None,
    *,
    deep: bool = False,
) -> dict[str, Any]:
    """Run read-only checks and return ``{ok, checked_at, deep, checks}``."""
    index_dir = Path(index_path)
    manifest_file = Path(manifest_path)
    checks: list[dict[str, str]] = []

    missing_files = [name for name in REQUIRED_INDEX_FILES if not (index_dir / name).is_file()]
    if missing_files:
        checks.append(
            _check("index_files", "fail", "缺少索引文件：" + ", ".join(missing_files))
        )
        return {"ok": False, "checked_at": _now_iso(), "deep": bool(deep), "checks": checks}
    checks.append(
        _check("index_files", "pass", "索引文件齐全（pages / chunks / bm25 / index_meta）")
    )

    meta: dict[str, Any] | None = None
    try:
        parsed = _loads_json((index_dir / "index_meta.json").read_text(encoding="utf-8"))
        if isinstance(parsed, dict) and parsed:
            meta = parsed
        elif isinstance(parsed, dict):
            checks.append(
                _check("index_meta", "fail", "index_meta.json 为空或缺少必要字段")
            )
        else:
            checks.append(_check("index_meta", "fail", "index_meta.json 不是 JSON 对象"))
    except (OSError, ValueError, UnicodeError):
        checks.append(_check("index_meta", "fail", "index_meta.json 无法读取或解析"))

    if meta is not None:
        bad_fields = [
            key
            for key in ("documents", "pages", "chunks")
            if not isinstance(meta.get(key), int) or isinstance(meta.get(key), bool)
        ]
        if bad_fields:
            checks.append(
                _check("index_meta", "fail", "index_meta 缺少整数字段：" + ", ".join(bad_fields))
            )
        else:
            checks.append(_check("index_meta", "pass", "index_meta 字段完整"))
            try:
                pages_rows = _count_nonempty_lines(index_dir / "pages.jsonl")
                chunk_rows = _count_nonempty_lines(index_dir / "chunks.jsonl")
                counts_match = pages_rows == meta["pages"] and chunk_rows == meta["chunks"]
                checks.append(
                    _check(
                        "row_counts",
                        "pass" if counts_match else "fail",
                        (
                            f"pages {pages_rows} 行 / chunks {chunk_rows} 行，与 index_meta "
                            f"（{meta['pages']} / {meta['chunks']}）一致"
                            if counts_match
                            else f"实际 pages {pages_rows} / chunks {chunk_rows}，"
                            f"index_meta 记录 {meta['pages']} / {meta['chunks']}"
                        ),
                    )
                )
            except (OSError, UnicodeError):
                checks.append(_check("row_counts", "fail", "无法读取 pages/chunks（文件损坏或非 UTF-8）"))

        docs_field = meta.get("docs")
        if not isinstance(docs_field, list):
            checks.append(_check("documents_count", "fail", "index_meta 缺少 docs 列表"))
        elif meta.get("documents") != len(docs_field):
            checks.append(
                _check(
                    "documents_count",
                    "fail",
                    f"index_meta.documents={meta.get('documents')} 与 docs 条目数 {len(docs_field)} 不一致",
                )
            )
        else:
            checks.append(_check("documents_count", "pass", "documents 计数与 docs 条目数一致"))

        built_at = meta.get("built_at_utc")
        try:
            if not isinstance(built_at, str) or not built_at.strip():
                raise ValueError("missing")
            datetime.fromisoformat(built_at.replace("Z", "+00:00"))
            checks.append(_check("built_at", "pass", f"构建时间 {built_at}"))
        except ValueError:
            checks.append(_check("built_at", "warn", "index_meta 未记录可解析的 built_at_utc"))

    manifest: dict[str, Any] | None = None
    try:
        loaded = _loads_json(manifest_file.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            manifest = loaded
        else:
            checks.append(_check("manifest", "fail", "manifest.json 不是 JSON 对象"))
    except (OSError, ValueError, UnicodeError):
        checks.append(_check("manifest", "fail", "manifest.json 无法读取或解析"))

    selected: list[dict[str, Any]] = []
    if manifest is not None:
        raw_selected = manifest.get("selected")
        if isinstance(raw_selected, list):
            selected = [item for item in raw_selected if isinstance(item, dict)]
            checks.append(_check("manifest", "pass", f"manifest 选中 {len(selected)} 份文档"))
            bad_names = [
                str(item.get("filename") or "")
                for item in selected
                if not is_safe_pdf_filename(str(item.get("filename") or ""))
            ]
            checks.append(
                _check(
                    "manifest_filenames",
                    "fail" if bad_names else "pass",
                    "manifest 含不安全的 PDF 文件名：" + ", ".join(bad_names[:5])
                    if bad_names
                    else "manifest 文件名均为单级文件名",
                )
            )
        else:
            checks.append(_check("manifest", "fail", "manifest 缺少 selected 列表"))

        if meta is not None:
            manifest_names = {
                str(item.get("filename")) for item in selected if item.get("filename")
            }
            docs = meta.get("docs")
            meta_names = {
                str(item.get("filename"))
                for item in (docs if isinstance(docs, list) else [])
                if isinstance(item, dict) and item.get("filename")
            }
            missing_in_index = sorted(manifest_names - meta_names)
            extra_in_index = sorted(meta_names - manifest_names)
            if missing_in_index or extra_in_index:
                parts = []
                if missing_in_index:
                    parts.append("清单有但索引缺少：" + ", ".join(missing_in_index[:5]))
                if extra_in_index:
                    parts.append("索引有但清单没有：" + ", ".join(extra_in_index[:5]))
                checks.append(_check("document_set", "fail", "；".join(parts)))
            else:
                checks.append(_check("document_set", "pass", "索引文档集合与 manifest 一致"))

            try:
                manifest_sha = hashlib.sha256(manifest_file.read_bytes()).hexdigest()
                recorded_sha = meta.get("manifest_sha256")
                if isinstance(recorded_sha, str) and recorded_sha.strip():
                    if recorded_sha == manifest_sha:
                        checks.append(_check("manifest_sha256", "pass", "索引记录的 manifest SHA-256 与当前清单一致"))
                    else:
                        checks.append(
                            _check(
                                "manifest_sha256",
                                "fail",
                                "manifest.json 已变化但索引未重建（sha256 不匹配）",
                            )
                        )
                else:
                    checks.append(
                        _check(
                            "manifest_sha256",
                            "warn",
                            "索引元数据未记录 manifest_sha256（旧索引）；重新运行 ingest.py 可写入",
                        )
                    )
            except OSError:
                checks.append(_check("manifest_sha256", "fail", "无法读取 manifest.json 计算 SHA-256"))

            pdf_root = resolve_pdf_dir(pdf_dir)
            if pdf_root is None:
                checks.append(
                    _check("source_pdfs", "warn", "未配置 PDF 源目录（DATASHEET_PDF_DIR / --pdf-dir），跳过源文件校验")
                )
            elif not pdf_root.is_dir():
                checks.append(_check("source_pdfs", "fail", "PDF 源目录不存在"))
            else:
                names = sorted(
                    n for n in manifest_names if n and is_safe_pdf_filename(n)
                )
                missing_pdfs = [name for name in names if not (pdf_root / name).is_file()]
                if missing_pdfs:
                    checks.append(
                        _check(
                            "source_pdfs",
                            "warn",
                            f"源目录缺少 {len(missing_pdfs)} 份 PDF（已构建索引仍可用）："
                            + ", ".join(missing_pdfs[:5]),
                        )
                    )
                else:
                    checks.append(_check("source_pdfs", "pass", f"源目录 PDF 齐全（{len(names)} 份）"))

                if deep:
                    targets = [
                        item
                        for item in selected
                        if isinstance(item.get("sha256"), str)
                        and item.get("filename")
                        and is_safe_pdf_filename(str(item["filename"]))
                        and (pdf_root / str(item["filename"])).is_file()
                    ]
                    mismatched: list[str] = []
                    unreadable: list[str] = []
                    for item in targets:
                        name = str(item["filename"])
                        try:
                            actual = _sha256_path(pdf_root / name)
                        except OSError:
                            unreadable.append(name)
                            continue
                        if actual != item["sha256"]:
                            mismatched.append(name)
                    if not targets:
                        checks.append(_check("pdf_sha256", "warn", "没有可校验 SHA-256 的源 PDF"))
                    elif mismatched or unreadable:
                        parts = []
                        if mismatched:
                            parts.append(
                                f"{len(mismatched)} 份 PDF 的 SHA-256 与 manifest 不一致："
                                + ", ".join(mismatched[:5])
                            )
                        if unreadable:
                            parts.append(
                                f"{len(unreadable)} 份 PDF 无法读取："
                                + ", ".join(unreadable[:5])
                            )
                        checks.append(_check("pdf_sha256", "fail", "；".join(parts)))
                    else:
                        checks.append(
                            _check("pdf_sha256", "pass", f"已校验 {len(targets)} 份源 PDF 的 SHA-256")
                        )

    ok = not any(item["status"] == "fail" for item in checks)
    return {"ok": ok, "checked_at": _now_iso(), "deep": bool(deep), "checks": checks}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only consistency checks for the local datasheet index."
    )
    parser.add_argument("--index", default=str(DEFAULT_INDEX_DIR))
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--pdf-dir", default=None, help="source PDF directory (falls back to DATASHEET_PDF_DIR)")
    parser.add_argument(
        "--deep",
        action="store_true",
        help="also verify SHA-256 of every source PDF against the manifest",
    )
    args = parser.parse_args(argv)
    result = run_checks(args.index, args.manifest, args.pdf_dir, deep=args.deep)
    for item in result["checks"]:
        print(f"{item['status'].upper():4} {item['name']}: {item['detail']}")
    fails = sum(1 for item in result["checks"] if item["status"] == "fail")
    warns = sum(1 for item in result["checks"] if item["status"] == "warn")
    print(
        f"SUMMARY: {'PASS' if result['ok'] else 'FAIL'} "
        f"({len(result['checks'])} checks, {warns} warnings, {fails} failures)"
    )
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
