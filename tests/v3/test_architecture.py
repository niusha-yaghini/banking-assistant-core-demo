"""V3 must keep imports pointing inward, including imports inside functions."""
import ast
from importlib.util import resolve_name
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "app" / "v3"
LAYERS = {
    "domain": {"domain"},
}
DRIVERS = {"fastapi", "starlette", "uvicorn", "httpx", "psycopg", "redis", "cryptography"}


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
                    permitted = parts[0] not in DRIVERS
                if not permitted:
                    violations.append(f"{path.relative_to(ROOT)}:{line} imports {target}")
    assert not violations, "\n".join(violations)


def test_financial_ledger_covers_the_application_port():
    from inspect import signature
    from app.v3.application.ports.financial import FinancialLedger
    from app.v3.storage.financial_ledger import PostgresLedger

    for name, method in vars(FinancialLedger).items():
        if not name.startswith("_") and callable(method):
            assert signature(getattr(PostgresLedger, name)) == signature(method), name
