"""Versioned internal records for M01; not authorization or execution grants.

These contracts establish identities, scope, lifecycle vocabulary and typed
payloads. Repositories, transitions, tool schemas, financial validation and
response components are implemented in their respective later milestones.
Do not treat successful model validation as proof of ownership or freshness.
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator


def _nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("Text must not be blank")
    return value  # Preserve original user text and whitespace.


Identifier = Annotated[str, Field(strict=True, min_length=1, max_length=128,
                                  pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")]
Text = Annotated[str, Field(strict=True, min_length=1), AfterValidator(_nonblank)]
NonNegativeInt = Annotated[int, Field(strict=True, ge=0)]
PositiveInt = Annotated[int, Field(strict=True, ge=1)]
JsonObject = dict[str, JsonValue]
Environment = Literal["MOCK", "SANDBOX", "PRODUCTION"]


class Contract(BaseModel):
    """Strict field sets; top-level immutable records, not deep-frozen storage."""

    model_config = ConfigDict(extra="forbid", frozen=True, validate_default=True,
                              allow_inf_nan=False)


class VersionedContract(Contract):
    schema_version: Literal[1] = 1

    @field_validator("schema_version", mode="before")
    @classmethod
    def exact_schema_version(cls, value):
        if type(value) is not int or value != 1:
            raise ValueError("Unsupported schema version")
        return value


class ConversationScope(Contract):
    customer_id: Identifier
    conversation_id: Identifier


class ScopedContract(VersionedContract):
    customer_id: Identifier
    conversation_id: Identifier

    @property
    def scope(self) -> ConversationScope:
        return ConversationScope(customer_id=self.customer_id, conversation_id=self.conversation_id)


class ValueReference(Contract):
    """A data reference only; M04 resolves paths and enforces types and scope."""

    observation_id: Identifier
    path: tuple[Identifier | NonNegativeInt, ...] = ()


def contains_reference(value):
    if isinstance(value,dict):
        return 'observation_id' in value or any(contains_reference(v) for v in value.values())
    if isinstance(value,list): return any(contains_reference(v) for v in value)
    return False
