"""Vendor financial contracts, deliberately separate from the read client.

Only the backend adapter builds payloads. Validate before committing a
dispatch reservation and at the HTTP boundary.
"""
import json
from pathlib import Path
from jsonschema import Draft202012Validator

_OPERATIONS = json.loads(Path(__file__).with_name('financial_operations.json').read_text(encoding='utf-8'))


def validate_payload(operation: str, payload: dict) -> None:
    spec = _OPERATIONS.get(operation)
    if spec is None or not isinstance(payload, dict) or not Draft202012Validator(spec['request_schema']).is_valid(payload):
        raise ValueError('INVALID_FINANCIAL_PAYLOAD')
