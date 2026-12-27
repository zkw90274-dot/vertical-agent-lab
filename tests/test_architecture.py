"""Dependency-direction guards for the 芯典 backend modules."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    package = path.relative_to(ROOT).with_suffix("").parts[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                base = package[: len(package) - (node.level - 1)]
                module = ".".join([*base, module]) if module else ".".join(base)
            if not module:
                continue
            modules.add(module)
            if module in ("real_datasheet_qa", "shared"):
                for alias in node.names:
                    if alias.name != "*":
                        modules.add(f"{module}.{alias.name}")
        elif isinstance(node, ast.Call):
            func = node.func
            is_dynamic = (
                isinstance(func, ast.Name) and func.id == "__import__"
            ) or (
                isinstance(func, ast.Attribute) and func.attr == "import_module"
            )
            if (
                is_dynamic
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                modules.add(node.args[0].value)
    return modules


def _hits(modules: set[str], forbidden: tuple[str, ...]) -> list[str]:
    found = []
    for module in sorted(modules):
        for prefix in forbidden:
            if module == prefix or module.startswith(prefix + "."):
                found.append(module)
                break
    return found


def test_shared_does_not_depend_on_agent_or_web_frameworks():
    forbidden = ("real_datasheet_qa", "fastapi", "uvicorn", "starlette")
    for name in ("config.py", "trace.py", "llm.py"):
        path = ROOT / "shared" / name
        assert not _hits(_imports(path), forbidden), f"shared/{name} has forbidden imports"


def test_core_modules_do_not_depend_on_web_or_desk():
    forbidden = (
        "real_datasheet_qa.web_app",
        "real_datasheet_qa.desk",
        "fastapi",
        "uvicorn",
        "starlette",
    )
    core_files = (
        "common.py",
        "ask.py",
        "retriever.py",
        "retrieval_v2.py",
        "retrieval_v3.py",
        "retrieval_hybrid.py",
        "retrieval_hybrid_v2.py",
        "ingest.py",
        "eval.py",
        "baseline.py",
        "build_questions.py",
        "verify_questions.py",
        "support_check.py",
        "stats_intervals.py",
        "kb_check.py",
        "index_snapshot.py",
    )
    for name in core_files:
        path = ROOT / "real_datasheet_qa" / name
        assert not _hits(_imports(path), forbidden), f"real_datasheet_qa/{name} has forbidden imports"


def test_desk_is_pure_presentation_and_web_app_dependencies_are_explicit():
    desk_imports = _imports(ROOT / "real_datasheet_qa" / "desk.py")
    assert not _hits(desk_imports, ("real_datasheet_qa.web_app", "fastapi", "uvicorn", "starlette"))

    allowed_internal = {
        "real_datasheet_qa",
        "real_datasheet_qa.desk",
        "real_datasheet_qa.ask",
        "real_datasheet_qa.common",
        "real_datasheet_qa.retriever",
        "real_datasheet_qa.kb_check",
    }
    web_imports = _imports(ROOT / "real_datasheet_qa" / "web_app.py")
    internal = {
        module
        for module in web_imports
        if module == "real_datasheet_qa" or module.startswith("real_datasheet_qa.")
    }
    assert internal <= allowed_internal, f"unexpected web_app internal imports: {sorted(internal - allowed_internal)}"
