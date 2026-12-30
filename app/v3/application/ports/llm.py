"""Model interface and provider-neutral result. Never include model reasoning."""
from dataclasses import dataclass, field
from typing import Protocol


class ProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class Reply:
    content: str
    calls: tuple[dict, ...] = ()
    input_tokens: int | None = None
    output_tokens: int | None = None
    # Technical metadata only; never retain the thinking text itself.
    finish_reason: str | None = field(default=None, compare=False)
    reasoning_present: bool = field(default=False, compare=False)
    provider_metrics: dict = field(default_factory=dict, compare=False)


class Provider(Protocol):
    async def infer(self, messages: list[dict], tools: list[dict]) -> Reply: ...
