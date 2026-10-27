"""Architecture rules for the rewrite, checked on every run (docs/rewrite/PLAN.md §4.2)."""
from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

GTM = Path(__file__).resolve().parents[2] / "gtm"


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


def test_files_stay_small():
    too_big = [
        f"{path.relative_to(GTM.parent)} has {count} lines"
        for path in sorted(GTM.rglob("*.py"))
        if (count := len(path.read_text().splitlines())) > 400
    ]
    assert too_big == []
