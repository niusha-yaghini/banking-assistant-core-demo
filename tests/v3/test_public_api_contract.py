"""Public route and schema baseline recorded before rearranging V3."""
import json
from pathlib import Path
from unittest.mock import patch

from app.main import create_app


def public_contract():
    # Construct routes only. Never open a connection or use a workstation profile.
    config = {
        "ENABLED": "true", "STORAGE_ENABLED": "true", "AGENT_ENABLED": "true",
        "DATABASE_URL": "postgresql://test@localhost/niusha_v3_test",
        "INTELLIGENCE_PROVIDER": "mock", "MOCK_BANKING_ENABLED": "true",
        "WORKFLOW_FIRST_ENABLED": "true", "TOOL_CATALOG_MODE": "hybrid",
        "FINANCIAL_WORKFLOWS_ENABLED": "true",
    }
    env = {"NIUSHA_V3_" + key: value for key, value in config.items()}
    with patch("app.main.read_environment", return_value=env):
        schema = create_app().openapi()
    return {"paths": schema["paths"], "schemas": schema["components"]["schemas"]}


def test_v3_http_contract():
    baseline = Path(__file__).with_name("v3-http-contract.json")
    assert public_contract() == json.loads(baseline.read_text(encoding="utf-8"))
