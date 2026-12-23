"""Adapters around each provider's official library.

Three rules hold for all of them:
- The address is set here, and only expected headers leave. The libraries otherwise read both from environment
  variables, and a stray one would send customers' keys to another server or bill another account.
  Redirects are refused for the same reason.
- The libraries' own retries are off (Google's makes four by default), so no attempt escapes the budget.
- Provider error text is dropped, because it can repeat part of the key.
"""

import ssl
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

import anthropic
import httpx2
import openai
from google import genai
from google.genai import _interactions_errors as interaction_errors  # not exported publicly yet
from google.genai import errors as google_errors
from google.genai.types import HttpOptions, HttpRetryOptions

from abp.model_gateway.types import (
    FailureKind,
    ModelProvider,
    ModelReply,
    ModelRequest,
    ProviderCode,
    ProviderError,
    Usage,
)

TIMEOUT_SECONDS = 180.0


def _status_kind(status: int) -> FailureKind:
    kinds: dict[int, FailureKind] = {
        401: "bad_key",
        402: "no_credit",
        403: "bad_key",
        404: "no_model",
        408: "timeout",
        429: "rate_limited",
        504: "timeout",
    }
    return kinds.get(status, "unavailable" if status >= 500 else "rejected")


def _failed(status: int, headers: Mapping[str, str], kind: FailureKind | None = None) -> ProviderError:
    try:
        retry_after = float(headers.get("retry-after", ""))
    except ValueError:
        retry_after = None
    kind = kind or _status_kind(status)
    return ProviderError(kind, maybe_billed=kind in ("timeout", "refused"), retry_after=retry_after)


def _never_arrived(exc: Exception) -> ProviderError:
    """No answer. Unless the connection itself failed, the provider may have done the work and charged for it."""
    cause: BaseException | None = exc
    while cause is not None:
        if isinstance(cause, (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout)):
            return ProviderError("unavailable")
        cause = cause.__cause__ or cause.__context__
    return ProviderError("timeout", maybe_billed=True)


_HEADERS = frozenset(
    [
        "host",
        "accept",
        "accept-encoding",
        "connection",
        "user-agent",
        "content-type",
        "content-length",
        "transfer-encoding",
    ]
)


class _Adapter:
    KEY_HEADER = "authorization"
    KEY_PREFIX = "Bearer "
    OWN_HEADERS: frozenset[str] = frozenset()  # other headers of this provider that we mean to send

    def __init__(self, transport: httpx2.BaseTransport | None = None) -> None:
        self._transport = transport  # tests pass one that answers without a network

    @contextmanager
    def _http(self, key: str) -> Iterator[httpx2.Client]:
        def only_expected_headers(request: httpx2.Request) -> None:
            for name in {n.lower() for n in request.headers} - _HEADERS - self.OWN_HEADERS:
                del request.headers[name]
            request.headers[self.KEY_HEADER] = self.KEY_PREFIX + key

        with httpx2.Client(
            transport=self._transport,
            timeout=httpx2.Timeout(TIMEOUT_SECONDS, connect=10),
            follow_redirects=False,
            event_hooks={"request": [only_expected_headers]},
        ) as client:
            yield client


class AnthropicProvider(_Adapter):
    OWN_HEADERS = frozenset({"anthropic-version"})
    # A refusal in one of these categories, before any output, is not charged.
    # https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback/pricing
    FREE_REFUSALS = frozenset({"cyber", "cryptanalysis", "general_harms", None})

    @contextmanager
    def _client(self, key: str) -> Iterator[anthropic.Anthropic]:
        try:
            with self._http(key) as http:
                yield anthropic.Anthropic(
                    api_key=key, base_url="https://api.anthropic.com", max_retries=0, http_client=http
                )
        except anthropic.APIStatusError as e:
            raise _failed(e.status_code, e.response.headers) from None
        except anthropic.APIConnectionError as e:
            raise _never_arrived(e) from None

    def check_key(self, key: str) -> None:
        with self._client(key) as client:
            client.models.list(limit=1)

    def complete(self, key: str, model_name: str, request: ModelRequest) -> ModelReply:
        messages: Any = [{"role": m.role, "content": m.text} for m in request.messages]
        with self._client(key) as client:
            reply = client.messages.create(
                model=model_name,
                max_tokens=request.max_output_tokens,
                system=request.system if request.system else anthropic.omit,
                messages=messages,
                thinking={"type": "adaptive"},
                output_config={"effort": request.effort},
            )
        used = reply.usage
        cached, written = used.cache_read_input_tokens or 0, used.cache_creation_input_tokens or 0
        refused = reply.stop_reason == "refusal"
        category = reply.stop_details.category if refused and reply.stop_details else None
        return ModelReply(
            # Part of an answer that ended in a refusal is not to be used.
            text="" if refused else "".join(b.text for b in reply.content if b.type == "text"),
            usage=Usage(used.input_tokens + cached + written, used.output_tokens, cached, written),
            refused=refused,
            truncated=reply.stop_reason in ("max_tokens", "model_context_window_exceeded"),
            billed=not (refused and used.output_tokens == 0 and category in self.FREE_REFUSALS),
            request_id=reply._request_id,
        )


class OpenAIProvider(_Adapter):
    @contextmanager
    def _client(self, key: str) -> Iterator[openai.OpenAI]:
        try:
            with self._http(key) as http:
                yield openai.OpenAI(
                    api_key=key, base_url="https://api.openai.com/v1", max_retries=0, http_client=http
                )
        except openai.APIStatusError as e:
            kind = "no_credit" if e.code == "insufficient_quota" else None
            raise _failed(e.status_code, e.response.headers, kind) from None
        except openai.APIConnectionError as e:
            raise _never_arrived(e) from None

    def check_key(self, key: str) -> None:
        with self._client(key) as client:
            client.models.list()

    def complete(self, key: str, model_name: str, request: ModelRequest) -> ModelReply:
        with self._client(key) as client:
            reply = client.responses.create(
                model=model_name,
                max_output_tokens=request.max_output_tokens,
                instructions=request.system if request.system else openai.omit,
                input=[{"role": m.role, "content": m.text} for m in request.messages],
                reasoning={"effort": request.effort},
                store=False,  # OpenAI otherwise keeps the conversation
                service_tier="default",  # a project setting could otherwise choose a dearer one
            )
        if reply.usage is None or reply.status not in ("completed", "incomplete"):
            raise ProviderError("unavailable", maybe_billed=True)
        used, reason = reply.usage, reply.incomplete_details and reply.incomplete_details.reason
        said_no = any(
            part.type == "refusal" for o in reply.output if o.type == "message" for part in o.content
        )
        refused = said_no or reason == "content_filter"
        return ModelReply(
            text="" if refused else reply.output_text,
            usage=Usage(
                used.input_tokens,
                used.output_tokens,
                used.input_tokens_details.cached_tokens,
                used.input_tokens_details.cache_write_tokens,
            ),
            refused=refused,
            truncated=reply.status == "incomplete" and not refused,
            request_id=reply._request_id,
        )


# Google's client prepares encryption for a second connection type we never use, which takes over a second
# each time. This context trusts no certificates, so that connection could not be used by accident either.
_NO_TLS = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


class GoogleProvider(_Adapter):
    KEY_HEADER, KEY_PREFIX = "x-goog-api-key", ""
    OWN_HEADERS = frozenset({"x-goog-api-client"})
    # Google reports a blocked answer as an error, without saying what it cost.
    # https://aistudio.google.com/docs/api-errors#generation-blocked-codes
    BLOCKED = frozenset(
        {"safety", "recitation", "language", "prohibited_content", "spii", "blocklist", "content_blocked"}
    )

    @classmethod
    def _kind(cls, body: Any) -> FailureKind | None:
        # In practice a wrong key gets 400 with this reason, although the documentation says 401.
        if "API_KEY_INVALID" in str(body):
            return "bad_key"
        error = body.get("error", body) if isinstance(body, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        return "refused" if code in cls.BLOCKED else None

    @contextmanager
    def _client(self, key: str) -> Iterator[genai.Client]:
        try:
            with self._http(key) as http:
                yield genai.Client(
                    api_key=key,
                    vertexai=False,
                    http_options=HttpOptions(
                        base_url="https://generativelanguage.googleapis.com",
                        timeout=int(TIMEOUT_SECONDS * 1000),
                        retry_options=HttpRetryOptions(attempts=1),
                        httpx_client=http,
                        async_client_args={"ssl": _NO_TLS},
                    ),
                )
        except google_errors.APIError as e:
            raise _failed(e.code or 500, {}, self._kind(e.details)) from None
        except interaction_errors.APIStatusError as e:
            raise _failed(e.status_code or 500, e.response.headers, self._kind(e.body)) from None
        except (interaction_errors.APIConnectionError, httpx2.TransportError) as e:
            raise _never_arrived(e) from None
        except interaction_errors.APIError:  # an answer that is neither a result nor a normal error
            raise ProviderError("unavailable", maybe_billed=True) from None

    def check_key(self, key: str) -> None:
        with self._client(key) as client:
            client.models.list(config={"page_size": 1})

    def complete(self, key: str, model_name: str, request: ModelRequest) -> ModelReply:
        body: dict[str, Any] = {"system_instruction": request.system} if request.system else {}
        with self._client(key) as client:
            reply: Any = client.interactions.create(
                model=model_name,
                input=[
                    {
                        "type": "user_input" if m.role == "user" else "model_output",
                        "content": [{"type": "text", "text": m.text}],
                    }
                    for m in request.messages
                ],
                generation_config={
                    "max_output_tokens": request.max_output_tokens,
                    "thinking_level": request.effort,
                },
                store=False,  # Google otherwise keeps the conversation
                cache_control={"mode": "off"},  # cache writes cost extra from 2027-01-12
                automatic_continuation=False,  # otherwise one call can become several
                **body,
            )
        used = reply.usage
        if used is None or reply.status not in ("completed", "incomplete"):
            raise ProviderError("unavailable", maybe_billed=True)
        return ModelReply(
            text=reply.output_text or "",
            usage=Usage(
                (used.total_input_tokens or 0) + (used.total_tool_use_tokens or 0),
                (used.total_output_tokens or 0) + (used.total_thought_tokens or 0),
                used.total_cached_tokens or 0,
            ),
            truncated=reply.status == "incomplete",
            request_id=reply.id or None,
        )


def default_providers(transport: httpx2.BaseTransport | None = None) -> dict[ProviderCode, ModelProvider]:
    return {
        "anthropic": AnthropicProvider(transport),
        "openai": OpenAIProvider(transport),
        "google": GoogleProvider(transport),
    }
