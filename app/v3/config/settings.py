"""V3-only environment parsing. No provider, storage or bank connection here."""

from typing import Annotated, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field, model_validator


class V3Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    environment: Literal["MOCK"] = "MOCK"
    # Approved starting values, not benchmark results. Used by later milestones.
    model: Annotated[str, Field(min_length=1, max_length=200)] = "qwen3.8:27b"
    num_ctx: int = Field(default=16384, ge=1024, le=1048576)
    max_output_tokens: int = Field(default=2048, ge=1, le=1048575)
    max_iterations: int = Field(default=8, ge=1, le=100)
    max_tool_calls: int = Field(default=20, ge=1, le=1000)
    max_concurrent_inferences: int = Field(default=1, ge=1, le=32)
    max_parallel_read_tools: int = Field(default=4, ge=1, le=32)
    inference_timeout_seconds: int = Field(default=180, ge=1, le=3600)
    run_timeout_seconds: int = Field(default=300, ge=1, le=86400)
    queue_timeout_seconds: int = Field(default=120, ge=1, le=3600)
    context_profile: Literal["chronological_adaptive", "state_first", "goal_first", "minimal"] = "chronological_adaptive"
    # Full catalog is the approved early baseline; hybrid implementation is M08.
    tool_catalog_mode: Literal["full", "hybrid"] = "full"
    observability_level: Literal["MINIMAL", "STANDARD", "DEBUG"] = "DEBUG"

    @model_validator(mode="after")
    def validate_budget(self):
        if not self.model.strip():
            raise ValueError("Model name must not be blank")
        if self.max_output_tokens >= self.num_ctx:
            raise ValueError("Output reserve must be smaller than context capacity")
        return self

    @classmethod
    def from_environment(cls, environment: Mapping[str, str | None]) -> "V3Settings":
        # Do not parse unrelated settings, and do not let an invalid dormant
        # option break V2 when V3 is explicitly disabled.
        enabled = environment.get("NIUSHA_V3_ENABLED", "false")
        if not isinstance(enabled, str) or enabled.strip().lower() not in {"true", "false"}:
            raise ValueError("Invalid V3 enable flag")
        if enabled.strip().lower() == "false":
            return cls()
        values = {name: environment[f"NIUSHA_V3_{name.upper()}"]
                  for name in cls.model_fields if name != "enabled"
                  and f"NIUSHA_V3_{name.upper()}" in environment}
        return cls.model_validate({"enabled": True, **values})
