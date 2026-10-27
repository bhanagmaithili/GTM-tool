"""Generate a Markdown inventory of GTM-tool HTTP routes, Celery beat entries and tasks.

Parses source with ast only; never imports or executes the repo's code.
Usage: python3 -I api_inventory.py <repo_root> > out.md
"""
import ast
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
ep_dir = root / "app/api/v1/endpoints"
METHODS = {"get", "post", "put", "patch", "delete"}


def const_str(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def router_prefix(tree):
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "router" for t in n.targets):
            call = n.value
            if isinstance(call, ast.Call):
                for kw in call.keywords:
                    if kw.arg == "prefix":
                        return const_str(kw.value) or ""
    return ""


def summary(fn):
    doc = ast.get_docstring(fn) or ""
    first = doc.strip().splitlines()[0] if doc.strip() else ""
    return first.replace("|", "/")[:110]


out = []
total = 0
modules = []
for path in sorted(ep_dir.glob("*.py")):
    if path.name.startswith("__"):
        continue
    tree = ast.parse(path.read_text())
    prefix = router_prefix(tree)
    rows = []
    for fn in tree.body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in fn.decorator_list:
            if (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute)
                    and dec.func.attr in METHODS and isinstance(dec.func.value, ast.Name)
                    and dec.func.value.id == "router"):
                sub = const_str(dec.args[0]) if dec.args else ""
                rows.append((dec.func.attr.upper(), f"/api/v1{prefix}{sub or ''}", fn.name, fn.lineno, summary(fn)))
    if rows:
        modules.append((path.name, prefix, rows))
        total += len(rows)

out.append(f"Generated from `app/api/v1/endpoints/*.py` by parsing decorators (no code executed). "
           f"{total} routes in {len(modules)} modules.\n")
for name, prefix, rows in modules:
    out.append(f"### `{name}` ({len(rows)} routes)\n")
    out.append("| Method | Path | Handler (line) | Docstring |")
    out.append("|---|---|---|---|")
    for m, p, fn, line, doc in rows:
        out.append(f"| {m} | `{p}` | `{fn}` (:{line}) | {doc} |")
    out.append("")

# Celery beat entries
celery = ast.parse((root / "app/celery_app.py").read_text())
beat = []
for n in ast.walk(celery):
    if isinstance(n, ast.keyword) and n.arg == "beat_schedule" and isinstance(n.value, ast.Dict):
        for k, v in zip(n.value.keys, n.value.values):
            name = const_str(k)
            task = sched = ""
            if isinstance(v, ast.Dict):
                for kk, vv in zip(v.keys, v.values):
                    key = const_str(kk)
                    if key == "task":
                        task = const_str(vv) or ""
                    elif key == "schedule":
                        sched = ast.unparse(vv)
            beat.append((name, task, sched))
out.append(f"## Celery beat schedule ({len(beat)} entries, `app/celery_app.py`)\n")
out.append("| Entry | Task | Schedule |")
out.append("|---|---|---|")
for name, task, sched in beat:
    out.append(f"| {name} | `{task}` | `{sched}` |")
out.append("")

# Celery task functions
tasks = []
for path in sorted((root / "app/tasks").glob("*.py")):
    tree = ast.parse(path.read_text())
    for fn in tree.body:
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in fn.decorator_list:
                target = dec.func if isinstance(dec, ast.Call) else dec
                txt = ast.unparse(target)
                if txt.endswith(".task") or txt.endswith("shared_task"):
                    tasks.append((path.name, fn.name, fn.lineno, summary(fn)))
out.append(f"## Celery tasks ({len(tasks)}, `app/tasks/*.py`)\n")
out.append("| Module | Task (line) | Docstring |")
out.append("|---|---|---|")
for mod, fn, line, doc in tasks:
    out.append(f"| `{mod}` | `{fn}` (:{line}) | {doc} |")
print("\n".join(out))
