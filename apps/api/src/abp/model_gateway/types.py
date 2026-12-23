"""What the rest of the platform says to a model and hears back, whoever the provider is."""

from dataclasses import dataclass
from typing import Literal, Protocol

ProviderCode = Literal["anthropic", "openai", "google"]
Effort = Literal["low", "medium", "high"]
FailureKind = Literal[
    "rate_limited", "unavailable", "timeout", "bad_key", "no_credit", "no_model", "rejected", "refused"
]

# Longer answers need streaming, which arrives with the agents that need it.
MAX_OUTPUT_TOKENS = 16_000


@dataclass(frozen=True)
class Message:
    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True)
class ModelRequest:
    messages: tuple[Message, ...]
    system: str | None = None
    max_output_tokens: int = 4_000  # includes the model's own reasoning, with every provider
    effort: Effort = "medium"

    def __post_init__(self) -> None:
        if not 1 <= self.max_output_tokens <= MAX_OUTPUT_TOKENS:
            raise ValueError(f"max_output_tokens must be between 1 and {MAX_OUTPUT_TOKENS}")
        if not self.messages or self.messages[-1].role != "user":
            raise ValueError("The last message must come from the user")


@dataclass(frozen=True)
class Usage:
    input_tokens: int  # everything sent, including the two cached parts below
    output_tokens: int  # everything generated, including reasoning
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass(frozen=True)
class ModelReply:
    text: str
    usage: Usage
    refused: bool = False
    truncated: bool = False
    billed: bool = True
    request_id: str | None = None


class ProviderError(Exception):
    """A failed call. Holds no provider text, because that can repeat part of a key."""

    def __init__(self, kind: FailureKind, *, maybe_billed: bool = False, retry_after: float | None = None):
        super().__init__(kind)
        self.kind: FailureKind = kind
        self.maybe_billed = maybe_billed  # the provider may have done the work without us seeing the answer
        self.retry_after = retry_after


class ModelProvider(Protocol):
    def check_key(self, key: str) -> None:
        """A free request that fails with ProviderError if the key does not work."""
        ...

    def complete(self, key: str, model_name: str, request: ModelRequest) -> ModelReply:
        """Makes exactly one attempt. The gateway decides about retries, because each one can cost money."""
        ...
