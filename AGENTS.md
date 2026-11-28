# AGENTS.md

## Project Context

This repository contains the research, architecture design,
and Proof of Concept of a Persian task-oriented banking
assistant.

Read README.md for project objectives and scope.

## Development Environment

- Python 3.12
- Windows development environment
- Use the existing .venv virtual environment.
- CPU-first development and evaluation.

## Architecture Principles

- Maintain a model-agnostic architecture.
- Evaluate both LLM and non-LLM approaches.
- Keep components modular, testable, and replaceable.
- Separate business logic from model-specific logic.
- Support FastAPI and MCP integration.
- Do not finalize architecture decisions without approval.

## Development Workflow

- Work on one approved Jira task at a time.
- Respect the current task scope.
- Explain significant changes before implementation.
- Ask before adding dependencies or changing architecture.
- Avoid unnecessary complexity and premature optimization.
- Do not implement future tasks without approval.

## Coding Standards

- Follow PEP 8.
- Use meaningful names and Python type hints.
- Prefer small, focused functions and modules.
- Validate inputs and handle errors explicitly.
- Write maintainable and testable code.
- Use English for code and technical documentation.
- Preserve Persian-language conversation support.

## Security and Privacy

- Use synthetic data and mock banking services only.
- Never access real customer data or production services.
- Never execute real financial transactions.
- Never expose credentials, tokens, or secrets.
- Do not access confidential files or external services
  without explicit authorization.
- Follow company security and AI usage policies.

## Banking Safety

- Treat model-generated outputs as untrusted inputs.
- Validate banking operations independently of models.
- Require mock authentication, explicit confirmation and transaction-bound mock OTP for simulated money transfers. Preserve approved financial invariants and duplicate prevention.
- Preserve session isolation.

## Testing and Evaluation

- Add tests for implemented functionality.
- Evaluate accuracy, latency, throughput, and reliability.
- Record actual benchmark results.
- Do not claim production scalability based solely
  on local PoC results.

## Git Workflow

- Work on poc/architecture.
- Keep main stable.
- Do not commit, push, merge, or switch branches
  without explicit approval.
- Do not commit generated datasets, model weights,
  virtual environments, or secrets.

## Current Phase

System Architecture Design — Complete; Synthetic Dataset Development Next.

Use docs/requirements/requirements.md as the canonical requirements source. Follow the approved scope and evaluation specifications.

The selected logical direction is the [Optimized Neural Hybrid Pipeline](docs/research/task_oriented_dialogue.md) with deterministic dialogue management and independent banking safeguards.

Prioritize Persian NLP, joint NLU, calibrated routing, and deterministic dialogue. The approved [NLP-First Modular Monolith](docs/research/backend_architecture.md) retains the full three-tier cascade with replaceable bounded inference workers, Redis session state, PostgreSQL authoritative mock financial storage, and simple MCP. Keep essential banking safeguards independent of models and defer unnecessary enterprise infrastructure.

Follow the approved [core architecture](docs/architecture/system_architecture.md), [NLU design](docs/architecture/nlu_engine_design.md) and [dialogue design](docs/architecture/dialogue_engine_design.md). The NLP-first Modular Monolith has five logical layers and a lightweight ConversationOrchestrator. Use model-independent Pydantic contracts and Protocol interfaces at meaningful boundaries. Implement the selected three-tier cascade with Multilingual MiniLM, ParsBERT and bounded constrained LLM interpretation. Preserve separate joint intent/entity models, deterministic state and policy, and independent banking validation. See the [external architecture review](docs/architecture/external_architecture_review.md) for advisory findings and deferred alternatives. Keep the implementation minimal.

Follow the [API and runtime](docs/architecture/api_and_runtime_design.md), [data storage](docs/architecture/data_storage_design.md), and [banking integration](docs/architecture/banking_integration_design.md) specifications. Use one FastAPI/AsyncIO process with a bounded `ThreadPoolExecutor` behind the replaceable worker interface, Redis JSON with WATCH / MULTI / EXEC conditional state updates, PostgreSQL authoritative financial state, and controlled persistent STDIO MCP. Task 04 architecture design is complete; formal Jira closure follows final correction review. Task 05 dataset work requires its own approved scope. Application implementation requires Project Foundation approval.

Do not begin architecture implementation until the
requirements, research, and architecture design phases
have been reviewed and approved.
