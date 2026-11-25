# Task-Oriented Dialogue Architecture

- Version: 0.1.5
- Status: Draft
- Jira: Task 03 — Research & Technical Investigation, Subtask 01 — AI & Conversational Intelligence Research

## Purpose and evidence

Describe the approved logical direction for Persian, synthetic banking conversations. The findings below are qualitative engineering reasoning. No project model or system measurements are available.

| System category | Distinguishing characteristic |
|---|---|
| Traditional rule-based chatbot | Matches rules or patterns and follows scripted paths. Predictable for known phrasing, with growing maintenance effort as variants multiply. |
| Conversational AI | Broad category of natural-language interaction systems, including scripted, neural and tool-assisted systems. |
| Task-oriented dialogue system | Tracks user goals, required information and outcomes across turns. It can combine learned interpretation with explicit task control. |
| End-to-end neural dialogue system | Learns more of the path from conversation history to action or response jointly. Separating faults and enforcing exact constraints can require additional interfaces and checks. |
| LLM-based assistant | Uses a language model for interpretation or generation. It can provide broad language coverage, with behavior, cost and latency dependent on model and workload. |
| Autonomous AI agent | Selects and sequences actions with greater autonomy. This PoC uses explicit policy and authorization for banking actions. |

| Architecture | Control, testing and evolution | Persian inference and resource implications |
|---|---|---|
| Traditional modular | Explicit policy and independently testable components support predictable operations, model replacement and incremental changes. Handwritten NLU rules can become difficult to extend. | Cheap patterns may handle narrow phrasing. Coverage of colloquial and mixed Persian depends on manually maintained rules or attached models. |
| End-to-end neural | Joint learning can reduce manual interfaces, but behavioral faults and safe action boundaries can be harder to isolate. Changes may require retraining. | Persian data coverage and serving cost depend on the model and training design. |
| LLM-centric | Flexible interpretation and generation. Explicit controllers are needed to keep transaction decisions testable and independent. Model changes can shift behavior. | Persian quality, compute, token-dependent latency and capacity require measurement. |
| Neural hybrid | Model-independent candidates feed deterministic state and execution. Typed boundaries aid localized testing and extension, at the cost of routing, calibration and state coordination. | Compact-first processing may reduce costly calls. Escalation and queues may increase tail latency. Persian quality and capacity remain hypotheses. |

## Selected logical architecture

The stakeholder selected the **Optimized Neural Hybrid Pipeline with Deterministic Dialogue Management**. Implement incrementally after required approvals. Task-oriented control fits banking because an interpretation can be useful while a transaction still requires trusted identity, ownership, validation and operation-specific gates.

```mermaid
flowchart TD
  Client["Mobile Banking Client / Simple Chat UI / Swagger UI"] --> API["FastAPI Interface"]
  API --> Context["Trusted Session Context and Request Validation"]
  Context --> Pre["Persian Text Preprocessing"]
  Context --> NLU["Three-Tier Neural NLU Engine"]
  Context --> State["Dialogue State Manager"]
  Pre --> NLU
  NLU --> Contract["Model-Agnostic NLU Output Contract"]
  Contract --> State
  State <--> Store["Session State Store"]
  State -->|Minimal authorized context| NLU
  State <--> Policy["Deterministic Dialogue Policy Engine"]
  Policy --> Dialogue["Dialogue Action Handling"]
  Policy --> Exec["Banking Operation Executor"]
  Exec --> Gates["Independent Banking Safety Gates"]
  Gates --> MCP["MCP Integration Boundary"]
  MCP <--> Bank["Stateful Mock Banking Service"]
  Bank <--> Data["Synthetic Banking Data and Financial Records"]
  MCP --> Exec
  Exec --> Result["Verified Operation Results"]
  Result --> State
  Dialogue --> NLG["Dynamic Template-Based NLG"]
  Policy --> NLG
  Policy --> Knowledge["Controlled Banking Knowledge"]
  Knowledge --> NLG
  NLG --> Final["Final Persian Response"]
```

FastAPI validates requests and supplies trusted session context to both layers. NLU receives only minimal authorized context and returns untrusted structured candidates. State and policy exchange versioned state and permitted actions. Clarification, collection and cancellation before an operation exists can be handled without a banking mutation. Cancellation of a persisted operation uses cancel_transfer; confirmation, OTP verification and material correction use their applicable authoritative MCP mutations. Banking actions pass through the executor, independent validation and applicable MCP capabilities. The mock service enforces financial invariants using its own authoritative records. Validated results, including explicit unknown outcomes, feed back into state and policy before NLG. Conversational state can reference a result but cannot establish financial truth. New turns and outcome feedback support multi-turn, sequential compound tasks and recovery.

Cross-cutting concerns include authentication, authorization, session isolation, concurrency control, error handling, financial consistency, privacy-safe observability, performance monitoring and model independence. This is a logical architecture. The [core design](../architecture/system_architecture.md) specifies five layers and a lightweight ConversationOrchestrator with feedback into state and policy. The approved [NLP-first modular backend](backend_architecture.md) uses Redis for versioned sessions, PostgreSQL for authoritative mock financial state, bounded inference workers and simple MCP. The [runtime](../architecture/api_and_runtime_design.md), [data](../architecture/data_storage_design.md) and [banking](../architecture/banking_integration_design.md) designs detail the local runtime, state and MCP boundary. Production topology remains open.

## Draw.io consistency review

Reviewed all ten pages of the [editable target architecture](../architecture/banking_assistant_optimized_architecture.drawio). System, cascade, joint heads, dialogue, execution, NLG, scale, data and integration align with the approved direction. Page 01 compresses executor/result and knowledge paths, expanded in pages 05–06. Page 02 labels unavailable outcomes in the contract but draws degradation into clarification. The text distinguishes user-resolvable clarification from a safe unavailable outcome when the service or budget fails. The approved architecture now includes authoritative gate mutations, correction-pending invalidation, safe pre-execution operation references, same-account rejection, and reconciled cancellation. Task 04 architecture decisions are selected; implementation details and evidence remain for their designated phases. No deployed behavior is implied.

## Traceability, limitations and references

BR-001, BR-002, BR-005, BR-006; FR-004–FR-016, FR-019–FR-024; NFR-006–NFR-008, NFR-010–NFR-014. Task 04 architecture and storage decisions are approved and documented. Project Foundation and implementation own executable interfaces, compatibility and verification; Task 05 requires its own approved scope. No deployed behavior is implied.

[Requirements](../requirements/requirements.md) · [PoC scope](../requirements/poc_scope.md) · [Evaluation metrics](../requirements/evaluation_metrics.md) · [NLU](nlu_approaches.md) · [Dialogue and NLG](dialogue_management_and_nlg.md) · [Comparison](ai_approach_comparison.md).

Academic references independently checked for arXiv identifiers, titles, and topical relevance: [Recent Advances and Challenges in Task-oriented Dialog System](https://arxiv.org/abs/2003.07490), [“Do you follow me?”: A Survey of Recent Approaches in Dialogue State Tracking](https://arxiv.org/abs/2207.14627). This check does not establish project-specific model performance, commercial-use licensing, package compatibility, or production suitability.

External resources pending verification: [MCP specification](https://modelcontextprotocol.io/specification).
