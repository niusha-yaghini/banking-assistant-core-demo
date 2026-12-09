# M17 — vLLM provider adapter

Base: M17-v9. Add an optional OpenAI-compatible provider without changing
financial workflows, database schema, model-selection semantics, or V2.

## Configuration

Keep the existing V3 MOCK/storage/workflow flags. Replace only the provider
and model settings and add the actual authorized private server address:

```dotenv
NIUSHA_V3_INTELLIGENCE_PROVIDER=vllm
NIUSHA_V3_MODEL=glm-5.3-flash
NIUSHA_V3_VLLM_URL=http://10.0.0.42:8000/v1
# NIUSHA_V3_VLLM_API_KEY=
```

The IP and port above are illustrative, not the company's endpoint. Both an
origin and an origin ending in `/v1` are supported. Literal loopback/RFC1918
IPv4 addresses only (same private-network policy as Ollama); no URL userinfo,
redirects, proxies from environment, public destinations, or arbitrary paths.
Use HTTPS if the authorized service offers it. Keep optional bearer credentials
in the local environment, not source, chats, or logs. Only synthetic data is
allowed. Server operator must enable native automatic tool selection and
compatible tool/reasoning parsers for the exact deployed model/template.

## Adapter

- Verify the configured served model using `GET /v1/models` once per instance.
- Send `POST /v1/chat/completions`, native `tools` and `tool_choice=auto`.
- Convert canonical validated assistant/tool history to OpenAI wire format;
  deterministic request-local call IDs link each tool result to its call.
- Decode response envelope; leave string arguments to the existing strict
  argument normalizer. All capability permissions, validation, budgets and
  financial confirmation rules remain in the existing runtime.
- Support structured finalization using `response_format: json_schema`.
- Record actual model tag, token usage, and allowed finish reason; do not
  retain reasoning text or authentication headers. No Ollama timing metrics
  are invented. Unavailable or invalid server replies fail closed.
- Local context budgeting still uses the existing UTF-8 bytes proxy; vLLM's
  advertised model capacity does not change the local context policy.
- Temperature/top_p/seed and output budget retain prior baseline; do not
  assume equal sampling behavior between models. Thinking is server default.
- `/api/v3/health` accepts `vllm`; it still reports runtime readiness, not a
  successful model call. Use the smoke script for real connectivity.

## Local smoke check

Run `python -m scripts.run_v3 --check-config` then
`python -m scripts.check_v3_vllm`. The script performs a synthetic plain-text
request, automatic tool selection, continuation with a synthetic tool result,
and JSON-schema finalization. It does not call banking services or print raw
model output. It fails if the model does not choose the offered tool. No
server installation or DB migration is needed for the client adapter.

Rollback: restore `NIUSHA_V3_INTELLIGENCE_PROVIDER=ollama` and the original
`NIUSHA_V3_MODEL` and `NIUSHA_V3_OLLAMA_URL` values. Keep the vLLM adapter.

## Verification

Local deterministic V3 suite: 961 passed, 23 skipped (external database tests).
14 new adapter cases including native multi-turn calls, structured finalization,
private endpoint policy, rejection paths and sanitized capture. The exact
company model/server, API auth, GLM parser, latency and banking task accuracy
were not exercised; perform the smoke test before Playground acceptance.
