"""Immutable, subtractive preferences for one authenticated account."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Value(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Name = Annotated[str, Field(min_length=1, max_length=80)]


class AgentPreferences(Value):
    retrieval_mode: Literal["default", "full_catalog", "on_demand_retrieval", "pre_retrieval"] = "default"
    disabled: tuple[Name, ...] = Field(default=(), max_length=256)
    pinned: tuple[Name, ...] = Field(default=(), max_length=64)
    top_k: int = Field(default=5, strict=True, ge=1, le=16)
    context_profile: Literal["default", "chronological_adaptive", "state_first", "goal_first", "minimal"] = "default"
    history_enabled: bool = Field(default=True, strict=True)
    narration_enabled: bool = Field(default=True, strict=True)
    fast_path_enabled: bool = Field(default=True, strict=True)

    @model_validator(mode="after")
    def disjoint(self):
        names = self.disabled + self.pinned
        if len(names) != len(set(names)):
            raise ValueError("Duplicate or disabled pin")
        return self


class PreferenceSnapshot(Value):
    revision: int = Field(default=0, ge=0, le=2**53-1, strict=True)
    preferences: AgentPreferences = AgentPreferences()
