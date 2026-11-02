"""Architecture rules for the rewrite, checked on every run (docs/rewrite/PLAN.md §4.2)."""
from __future__ import annotations

import ast
import importlib
import inspect
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from fastapi import params
from pydantic.fields import FieldInfo

GTM =Path(__file__).resolve().parents[2] / "gtm"


def _imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


def _violations(root: Path, forbidden: tuple[str, ...]) -> list[str]:
    found = []
    for path in sorted(root.rglob("*.py")):
        for name in sorted(_imports(path)):
            if any(name == prefix or name.startswith(prefix + ".") for prefix in forbidden):
                found.append(f"{path.relative_to(GTM.parent)} imports {name}")
    return found


def test_gtm_never_imports_the_legacy_app():
    assert _violations(GTM, ("app",)) == []


def test_platform_imports_no_module_and_not_the_composition_root():
    assert _violations(GTM / "platform", ("gtm.modules", "gtm.app")) == []


def test_modules_do_not_import_the_composition_root():
    assert _violations(GTM / "modules", ("gtm.app",)) == []


def test_operation_ids_are_unique_for_the_generated_client():
    from gtm.app import create_app

    spec = create_app().openapi()
    operation_ids = [op["operationId"] for path in spec["paths"].values() for op in path.values()]
    duplicates = [name for name, count in Counter(operation_ids).items() if count > 1]
    assert duplicates == []


def _route_calls(path: Path) -> Iterator[tuple[ast.Call, Any]]:
    """Each call in this file to a function in an api module, as `api.route(...)` or `route(...)`, with the function it reaches."""
    tree = ast.parse(path.read_text(), filename=str(path))
    own = ".".join(path.relative_to(GTM.parent).with_suffix("").parts)
    known = {node.name: (own, node.name) for node in tree.body if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)}
    known |= {
        alias.asname or alias.name: (node.module, alias.name)
        for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module and node.level == 0
        for alias in node.names
    }  # fmt: skip
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        if isinstance(call.func, ast.Name) and call.func.id in known:
            module, name = known[call.func.id]
        elif isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name) and call.func.value.id in known:
            module, name = ".".join(known[call.func.value.id]), call.func.attr
        else:
            continue
        if module.startswith("gtm.") and module.endswith("api") and inspect.isfunction(function := getattr(importlib.import_module(module), name, None)):
            yield call, function


def test_a_route_called_as_a_function_is_passed_what_fastapi_would_fill_in():
    """Left out, the parameter gets FastAPI's Query object rather than its default, which fails only when the call runs."""
    left_out = []
    for path in sorted(GTM.rglob("*.py")):
        for call, function in _route_calls(path):
            if any(keyword.arg is None for keyword in call.keywords) or any(isinstance(arg, ast.Starred) for arg in call.args):
                continue
            signature = inspect.signature(function)
            passed = signature.bind_partial(*call.args, **{keyword.arg: keyword.value for keyword in call.keywords}).arguments
            missing = [name for name, p in signature.parameters.items() if isinstance(p.default, FieldInfo | params.Depends) and name not in passed]
            if missing:
                left_out.append(f"{path.relative_to(GTM.parent)}:{call.lineno} calls {function.__name__} without {', '.join(missing)}")
    assert left_out == []


def test_files_stay_small():
    too_big = [
        f"{path.relative_to(GTM.parent)} has {count} lines"
        for path in sorted(GTM.rglob("*.py"))
        if (count := len(path.read_text().splitlines())) > 400
    ]
    assert too_big == []
