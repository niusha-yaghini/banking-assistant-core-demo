"""Export the running profile's shared contract without starting a server."""
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from standalone.server import application

path = root / "contracts/openapi.json"
path.write_text(json.dumps(application().openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(path)
