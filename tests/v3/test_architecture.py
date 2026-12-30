"""V3 must keep imports pointing inward, including imports inside functions."""
import ast
from importlib.util import resolve_name
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "app" / "v3"
LAYERS = {
    "domain": {"domain"},
    "application": {"domain", "application"},
    "api": {"api", "application", "domain"},
    "infrastructure": {"infrastructure", "application", "domain"},
    "persistence": {"persistence", "application", "domain"},
}
FRAMEWORKS = {"fastapi", "starlette", "uvicorn"}
NETWORK = {"httpx", "requests", "aiohttp", "cryptography"}
STORAGE = {"psycopg", "redis", "sqlalchemy", "asyncpg"}
ALLOWED_DRIVERS = {"api": FRAMEWORKS, "infrastructure": NETWORK, "persistence": STORAGE}


def imports(path):
    package = ".".join(("app", "v3", *path.parent.relative_to(ROOT).parts))
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                yield node.lineno, item.name
        elif isinstance(node, ast.ImportFrom):
            source = resolve_name("." * node.level + (node.module or ""), package)
            for item in node.names:
                yield node.lineno, f"{source}.{item.name}"


def test_inward_dependencies():
    violations = []
    for layer, allowed in LAYERS.items():
        files = list((ROOT / layer).rglob("*.py"))
        assert files, layer
        for path in files:
            for line, target in imports(path):
                parts = target.split(".")
                if parts[0] == "app":
                    permitted = len(parts) >= 3 and parts[1] == "v3" and parts[2] in allowed
                else:
                    forbidden = (NETWORK | STORAGE | FRAMEWORKS) - ALLOWED_DRIVERS.get(layer, set())
                    permitted = parts[0] not in forbidden
                if not permitted:
                    violations.append(f"{path.relative_to(ROOT)}:{line} imports {target}")
    assert not violations, "\n".join(violations)


def test_financial_ledger_covers_the_application_port():
    from inspect import signature
    from app.v3.application.ports.financial import FinancialLedger
    from app.v3.persistence.financial_ledger import PostgresLedger

    for name, method in vars(FinancialLedger).items():
        if not name.startswith("_") and callable(method):
            assert signature(getattr(PostgresLedger, name)) == signature(method), name


def test_no_unclassified_v3_code():
    # All runtime modules must be covered. Entry points and their factories
    # build concrete services and are never dependencies of a layer.
    entry_points = {"__init__.py", "bootstrap.py", "storage/__init__.py", "storage/migrate.py"}
    unclassified = []
    for path in ROOT.rglob("*.py"):
        relative = path.relative_to(ROOT)
        if relative.parts[0] in {*LAYERS, "composition"} or relative.as_posix() in entry_points:
            continue
        unclassified.append(relative.as_posix())
    assert not unclassified


def test_sql_execution_stays_in_persistence():
    violations = []
    for layer in ("domain", "application", "api", "infrastructure"):
        for path in (ROOT / layer).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and "niusha_v3." in node.value:
                    violations.append(f"{path.relative_to(ROOT)}:{node.lineno}")
    assert not violations, violations


def test_layer_modules_have_no_import_cycles():
    """Include deferred imports and both module and symbol imports."""
    from graphlib import TopologicalSorter

    modules = {}
    for layer in LAYERS:
        for path in (ROOT / layer).rglob("*.py"):
            name = ".".join(("app", "v3", *path.relative_to(ROOT).with_suffix("").parts))
            modules[name.removesuffix(".__init__")] = path

    graph = TopologicalSorter()
    for name, path in modules.items():
        for _, symbol in imports(path):
            dependency = symbol if symbol in modules else symbol.rpartition(".")[0]
            if dependency in modules:
                graph.add(name, dependency)
    graph.prepare()


def test_application_can_load_independently_of_adapters():
    # Run in a fresh interpreter. The test runner itself imports FastAPI.
    import subprocess
    import sys

    code = """
from importlib import import_module
from pathlib import Path
import sys

for layer in ('domain', 'application'):
    for path in sorted(Path('app', 'v3', layer).rglob('*.py')):
        import_module('.'.join(path.with_suffix('').parts).removesuffix('.__init__'))
    outer = {m for m in sys.modules if m.startswith('app.v3.') and m.split('.')[2] not in ('domain', layer)}
    assert not outer, outer
    drivers = {'fastapi', 'httpx', 'psycopg', 'redis', 'cryptography'} & set(sys.modules)
    assert not drivers, drivers
"""
    subprocess.run([sys.executable, "-c", code], check=True, cwd=ROOT.parents[1], timeout=30)
