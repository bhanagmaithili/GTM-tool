"""Which classic /api/v1 routes the frontend still calls, and which nothing in the app calls.

The input to §7.4 step 7 (delete a module's legacy routes once it is signed off).
Parses the backend with ast and greps the frontend for path literals; never
imports or executes the repo's code.
Usage: python3 -I classic_callers.py <repo_root> > out.md
"""
import ast
import collections
import pathlib
import re
import sys

root = pathlib.Path(sys.argv[1])
METHODS = {"get", "post", "put", "patch", "delete"}


def const_str(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def routes():
    for path in sorted((root / "app/api/v1/endpoints").glob("*.py")):
        if path.name.startswith("__"):
            continue
        tree = ast.parse(path.read_text())
        prefix = ""
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "router" for t in n.targets):
                if isinstance(n.value, ast.Call):
                    prefix = next((const_str(k.value) or "" for k in n.value.keywords if k.arg == "prefix"), "")
        for fn in tree.body:
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in fn.decorator_list:
                if (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.func.attr in METHODS
                        and isinstance(dec.func.value, ast.Name) and dec.func.value.id == "router"):
                    sub = const_str(dec.args[0]) if dec.args else ""
                    yield path.name, dec.func.attr.upper(), f"/api/v1{prefix}{sub or ''}"


def norm(p):
    p = re.sub(r"\$\{[^}]*\}", "{}", p)
    p = re.sub(r"\{[A-Za-z_][A-Za-z0-9_]*(:path)?\}", "{}", p)
    return p.split("?")[0].rstrip("/")


def kind(rel):
    if rel.startswith("frontend/public/"):
        return "public"
    if re.match(r"frontend/src/(app|shared|features)/", rel):
        return "rebuilt"
    return "classic shell"


literals = []
for pattern in ("frontend/src/**/*.ts", "frontend/src/**/*.tsx", "frontend/public/**/*.js", "frontend/public/**/*.html"):
    for path in root.glob(pattern):
        rel = path.relative_to(root).as_posix()
        if ".test." in rel or "/generated/" in rel:
            continue
        for m in re.finditer(r"/api/v1/[^\"'`\s)]*", path.read_text(errors="ignore")):
            literals.append((norm(m.group(0)), kind(rel), path.name))


def callers(route, exact):
    # A literal that spells another route exactly (/auth/users/all) doesn't also call /auth/users/{id}.
    # Methods aren't told apart: a path counts as called whatever the method.
    target = norm(route)
    regex = re.compile("^" + re.escape(target).replace(r"\{\}", "[^/]+") + "$")
    return [(k, f) for lit, k, f in literals if lit == target or (lit not in exact and regex.match(lit))]


def external(route):
    # Webhooks, OAuth returns, and the download links Zippy puts in its answers.
    return "/webhooks/" in route or route.endswith("/callback") or route.startswith("/api/v1/zippy/documents/")


rows = []
classic = list(routes())
exact = {norm(route) for _, _, route in classic}
for module, method, route in classic:
    found = callers(route, exact)
    kinds = sorted({k for k, _ in found})
    who = " + ".join(kinds) if kinds else ("external" if external(route) else "nothing")
    rows.append((module, method, route, who, sorted({f for _, f in found})))

totals = collections.Counter(who for *_, who, _ in rows)
print(f"{len(rows)} classic routes: " + ", ".join(f"{n} {who}" for who, n in totals.most_common()) + ".\n")
print("| Module | Rebuilt app | Classic shell | External | Nothing |")
print("|---|---|---|---|---|")
by_module = collections.defaultdict(collections.Counter)
for module, _, _, who, _ in rows:
    for part in who.split(" + "):
        by_module[module][part] += 1
for module, c in sorted(by_module.items()):
    print(f"| `{module}` | {c['rebuilt'] or ''} | {c['classic shell'] or ''} | {c['external'] or ''} | {c['nothing'] or ''} |")
print("\n### Routes nothing in the app calls\n")
print("| Module | Method | Path |")
print("|---|---|---|")
for module, method, route, who, _ in rows:
    if who == "nothing":
        print(f"| `{module}` | {method} | `{route}` |")
print("\n### Routes only external senders call\n")
print("| Module | Method | Path |")
print("|---|---|---|")
for module, method, route, who, _ in rows:
    if who == "external":
        print(f"| `{module}` | {method} | `{route}` |")
print("\n### Routes the classic shell still calls\n")
print("| Module | Method | Path | From |")
print("|---|---|---|---|")
for module, method, route, who, files in rows:
    if "classic shell" in who:
        print(f"| `{module}` | {method} | `{route}` | {', '.join(files)} |")
