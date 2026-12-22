"""Public health contract; does not advertise unavailable capabilities."""

from typing import Literal

from app.v3.domain.version import ASSISTANT_VERSION, MILESTONE, SCHEMA_VERSION
from app.v3.application.contracts import Contract
from ..application.health import FoundationStatus


class FoundationHealth(Contract):
    assistant_version: Literal["v3"] = ASSISTANT_VERSION
    milestone: Literal["M01"] = MILESTONE
    schema_version: Literal[1] = SCHEMA_VERSION
    status: FoundationStatus
    ready: bool
    environment: Literal["MOCK"] | None = None
    agent_available: Literal[False] = False
    persistence_available: Literal[False] = False
    banking_available: Literal[False] = False


class StorageHealth(FoundationHealth):
    milestone: Literal["M02"] = "M02"
    persistence_available: bool = False
    storage_status: Literal["ready", "unavailable"]
    redis_status: Literal["ready", "unavailable", "disabled"]


class AgentHealth(StorageHealth):
    milestone: Literal["M04", "M05", "M06", "M07", "M08", "M09", "M10", "M11", "M12", "M13", "M14", "M15", "M16", "M17"] = "M15"
    context_profile: Literal["chronological_adaptive", "state_first", "goal_first", "minimal"] = "chronological_adaptive"
    tool_catalog_mode: Literal["full", "hybrid"] = "full"
    release_status: Literal["acceptance_pending"] = "acceptance_pending"
    batch_operations_available: bool = False
    history_recovery_available: bool = False
    evaluation_available: bool = False
    workflow_first_available: bool = False
    banking_provider: Literal["local_mock", "omidbank"] = "local_mock"
    financial_workflows_available: bool = False
    interaction_available: bool = False
    response_engine_available: bool = False
    memory_available: bool = False
    semantic_query_available: bool = False
    computation_available: bool = False
    banking_available: bool = False
    agent_available: bool = False
    provider: Literal["ollama", "vllm", "mock"]
