"""Container-local readiness probe; no demo credentials are needed."""
import json
import os
from urllib.request import build_opener, ProxyHandler

url = "http://127.0.0.1:" + os.getenv("BANK_API_PORT", "7060") + "/health/ready"
with build_opener(ProxyHandler({})).open(url, timeout=3) as response:
    data = json.load(response)
    if response.status != 200 or data.get("status") != "ready" or data.get("mode") != "simulator":
        raise SystemExit(1)
