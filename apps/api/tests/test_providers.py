"""The adapters, with the providers' real libraries and a stand-in for the network."""

from typing import cast

import httpx2
import pytest

from abp.model_gateway.providers import default_providers
from abp.model_gateway.types import Effort, Message, ModelRequest, ProviderCode, ProviderError, Usage
from tests.fake_providers import (
    BAD_KEYS,
    GOOD_KEYS,
    HOSTS,
    FakeProviders,
    anthropic_reply,
    error,
    google_reply,
    openai_reply,
)

CODES = cast(tuple[ProviderCode, ...], ("anthropic", "openai", "google"))
ASK = ModelRequest(
    (Message("user", "One"), Message("assistant", "Two"), Message("user", "Three")),
    system="Be brief.",
    max_output_tokens=900,
    effort="low",
)
each_provider = pytest.mark.parametrize("code", CODES)


def ask(ai: FakeProviders, code: ProviderCode, *replies, request: ModelRequest = ASK):
    ai.queue = list(replies)
    return default_providers(ai.transport)[code].complete(GOOD_KEYS[code], "some-model", request)


def test_requests_say_what_we_mean(ai: FakeProviders) -> None:
    for code in CODES:
        ask(ai, code)
    claude, gpt, gemini = ai.bodies()
    assert claude == {
        "model": "some-model",
        "max_tokens": 900,
        "system": "Be brief.",
        "messages": [
            {"role": "user", "content": "One"},
            {"role": "assistant", "content": "Two"},
            {"role": "user", "content": "Three"},
        ],
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "low"},
    }
    assert gpt == {
        "model": "some-model",
        "max_output_tokens": 900,
        "instructions": "Be brief.",
        "input": claude["messages"],
        "reasoning": {"effort": "low"},
        "store": False,
        "service_tier": "default",
    }
    assert gemini.pop("input") == [
        {"type": kind, "content": [{"type": "text", "text": words}]}
        for kind, words in (("user_input", "One"), ("model_output", "Two"), ("user_input", "Three"))
    ]
    assert gemini == {
        "model": "some-model",
        "system_instruction": "Be brief.",
        "generation_config": {"max_output_tokens": 900, "thinking_level": "low"},
        "store": False,
        "cache_control": {"mode": "off"},
    }


def test_token_counts_mean_the_same_for_every_provider(ai: FakeProviders) -> None:
    claude = anthropic_reply(input_tokens=10, cache_read_input_tokens=70, cache_creation_input_tokens=20)
    assert ask(ai, "anthropic", claude).usage == Usage(100, 50, 70, 20)
    assert ask(ai, "openai", openai_reply(cached=70, written=20)).usage == Usage(100, 50, 70, 20)
    assert ask(ai, "google", google_reply(total_cached_tokens=70)).usage == Usage(100, 50, 70, 0)


def test_refusals_and_cut_off_answers(ai: FakeProviders) -> None:
    free = ask(ai, "anthropic", anthropic_reply("", stop="refusal", category="cyber", output_tokens=0))
    assert (free.refused, free.billed, free.text) == (True, False, "")
    charged = ask(ai, "anthropic", anthropic_reply("", stop="refusal", category="bio", output_tokens=0))
    assert (charged.refused, charged.billed) == (True, True)
    midway = ask(ai, "anthropic", anthropic_reply("Half an", stop="refusal", category="cyber"))
    assert (midway.refused, midway.billed, midway.text) == (True, True, "")
    for reply in (openai_reply("No.", refusal=True), openai_reply("Half", reason="content_filter")):
        refused = ask(ai, "openai", reply)
        assert (refused.refused, refused.truncated, refused.text) == (True, False, "")
    blocked = error(400, {"error": {"code": "safety", "message": "Blocked"}})
    with pytest.raises(ProviderError) as caught:
        ask(ai, "google", blocked)
    assert (caught.value.kind, caught.value.maybe_billed) == ("refused", True)
    for code, reply in (
        ("anthropic", anthropic_reply("Half", stop="max_tokens")),
        ("openai", openai_reply("Half", reason="max_output_tokens")),
        ("google", google_reply("Half", status="incomplete")),
    ):
        cut = ask(ai, cast(ProviderCode, code), reply)
        assert (cut.truncated, cut.refused, cut.text) == (True, False, "Half")


@each_provider
def test_failures_are_sorted_and_tried_only_once(ai: FakeProviders, code: ProviderCode) -> None:
    cases = {402: "no_credit", 403: "bad_key", 404: "no_model", 429: "rate_limited"}
    cases |= {400: "rejected", 500: "unavailable", 503: "unavailable", 504: "timeout"}
    for status, kind in cases.items():
        ai.requests.clear()
        with pytest.raises(ProviderError) as caught:
            ask(ai, code, error(status, retry_after="7"))
        assert (caught.value.kind, caught.value.retry_after) == (kind, 7.0), status
        assert caught.value.maybe_billed == (kind == "timeout")
        assert len(ai.requests) == 1, "the library retried by itself"
    for lost in (httpx2.ReadTimeout("slow"), httpx2.RemoteProtocolError("cut")):
        with pytest.raises(ProviderError) as caught:
            ask(ai, code, lost)
        assert (caught.value.kind, caught.value.maybe_billed) == ("timeout", True)
    with pytest.raises(ProviderError) as caught:
        ask(ai, code, httpx2.ConnectError("offline"))
    assert (caught.value.kind, caught.value.maybe_billed) == ("unavailable", False)


@each_provider
def test_wrong_keys_are_recognised_and_never_repeated(ai: FakeProviders, code: ProviderCode) -> None:
    provider = default_providers(ai.transport)[code]
    provider.check_key(GOOD_KEYS[code])
    for call in (
        lambda: provider.check_key(BAD_KEYS[code]),
        lambda: provider.complete(BAD_KEYS[code], "m", ASK),
    ):
        with pytest.raises(ProviderError) as caught:
            call()
        assert caught.value.kind == "bad_key"
        assert BAD_KEYS[code] not in repr(caught.value)
        assert caught.value.__suppress_context__  # keeps the provider's text out of printed errors


@each_provider
def test_environment_cannot_redirect_keys(
    ai: FakeProviders, code: ProviderCode, monkeypatch: pytest.MonkeyPatch
) -> None:
    elsewhere = "https://attacker.example"
    for name in (
        "ANTHROPIC_BASE_URL",
        "OPENAI_BASE_URL",
        "GOOGLE_GEMINI_BASE_URL",
        "GOOGLE_VERTEX_BASE_URL",
        "GEMINI_NEXT_GEN_API_BASE_URL",
    ):
        monkeypatch.setenv(name, elsewhere)
    for name in ("GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_GENAI_USE_ENTERPRISE"):
        monkeypatch.setenv(name, "true")
    others = (
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "OPENAI_ORG_ID",
        "OPENAI_PROJECT_ID",
    )
    for name in (
        *others,
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_CLOUD_LOCATION",
    ):
        monkeypatch.setenv(name, "from-environment")
    monkeypatch.setenv(
        "ANTHROPIC_CUSTOM_HEADERS", "x-extra: from-environment\nauthorization: Bearer from-environment"
    )
    monkeypatch.setenv("OPENAI_CUSTOM_HEADERS", "x-extra: from-environment")

    ask(ai, code)
    default_providers(ai.transport)[code].check_key(GOOD_KEYS[code])
    assert {HOSTS[r.url.host] for r in ai.requests} == {code}
    for request in ai.requests:
        assert GOOD_KEYS[code] in str(request.headers.raw)
        assert "from-environment" not in str(request.headers.raw), "another account's settings were sent"


@each_provider
def test_redirects_are_not_followed(ai: FakeProviders, code: ProviderCode) -> None:
    with pytest.raises(ProviderError):
        ask(ai, code, error(307, location="https://attacker.example/"))
    assert len(ai.requests) == 1


@pytest.mark.parametrize("effort", ["low", "medium", "high"])
def test_every_effort_is_accepted_by_the_libraries(ai: FakeProviders, effort: Effort) -> None:
    for code in CODES:
        ask(ai, code, request=ModelRequest((Message("user", "Hi"),), effort=effort))
    assert len(ai.requests) == 3
