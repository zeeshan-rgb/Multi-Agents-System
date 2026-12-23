"""TEST DOUBLE. Stands in for the three AI providers so that tests cost nothing and need no network.

It replaces only the network: the providers' real libraries and our real adapters run unchanged.
The response bodies follow the providers' documentation as read on 2026-12-23.
"""

import json
import threading
from collections.abc import Callable
from typing import Any

import httpx2

HOSTS = {
    "api.anthropic.com": "anthropic",
    "api.openai.com": "openai",
    "generativelanguage.googleapis.com": "google",
}
GOOD_KEYS = {
    "anthropic": "sk-ant-api03-test-double-key-AAAA",
    "openai": "sk-proj-test-double-key-BBBB",
    "google": "AQ.test-double-key-CCCC",
}
BAD_KEYS = {
    "anthropic": "sk-ant-api03-wrong-key-XXXX",
    "openai": "sk-proj-wrong-test-key-YYYY",
    "google": "AQ.wrong-test-key-ZZZZ",
}
Reply = httpx2.Response | Exception | Callable[[httpx2.Request], httpx2.Response]


def anthropic_reply(
    text: str = "Hello", *, stop: str = "end_turn", category: str | None = None, **usage: int
) -> httpx2.Response:
    counts = {"input_tokens": 100, "output_tokens": 50} | usage
    body = {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "test-double",
        "content": [{"type": "text", "text": text}] if text else [],
        "stop_reason": stop,
        "stop_sequence": None,
        "stop_details": {"type": "refusal", "category": category} if stop == "refusal" else None,
        "usage": counts,
    }
    return httpx2.Response(200, json=body, headers={"request-id": "req_test"})


def openai_reply(
    text: str = "Hello",
    *,
    refusal: bool = False,
    reason: str | None = None,
    cached: int = 0,
    written: int = 0,
    sent: int = 100,
    made: int = 50,
) -> httpx2.Response:
    part = {"type": "refusal", "refusal": text} if refusal else {"type": "output_text", "text": text}
    body = {
        "id": "resp_test",
        "object": "response",
        "created_at": 0,
        "status": "incomplete" if reason else "completed",
        "incomplete_details": {"reason": reason} if reason else None,
        "model": "test-double",
        "output": [
            {
                "type": "message",
                "id": "m",
                "role": "assistant",
                "status": "completed",
                "content": [part | ({} if refusal else {"annotations": []})],
            }
        ],
        "usage": {
            "input_tokens": sent,
            "input_tokens_details": {"cached_tokens": cached, "cache_write_tokens": written},
            "output_tokens": made,
            "output_tokens_details": {"reasoning_tokens": 10},
            "total_tokens": sent + made,
        },
    }
    return httpx2.Response(200, json=body, headers={"x-request-id": "req_test"})


def google_reply(text: str = "Hello", *, status: str = "completed", **usage: int) -> httpx2.Response:
    counts = {"total_input_tokens": 100, "total_output_tokens": 30, "total_thought_tokens": 20} | usage
    steps = [{"type": "model_output", "content": [{"type": "text", "text": text}]}]
    return httpx2.Response(
        200,
        json={"id": "int_test", "status": status, "model": "test-double", "steps": steps, "usage": counts},
    )


def error(status: int, body: Any = None, **headers: str) -> httpx2.Response:
    named = {k.replace("_", "-"): v for k, v in headers.items()}
    return httpx2.Response(status, json=body or {"error": {"message": "test"}}, headers=named)


REPLIES: dict[str, Callable[..., httpx2.Response]] = {
    "anthropic": anthropic_reply,
    "openai": openai_reply,
    "google": google_reply,
}


class FakeProviders:
    """Answers politely by default. Put replies in `queue` to script what happens next."""

    def __init__(self) -> None:
        self.transport = httpx2.MockTransport(self._handle)
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self.queue: list[Reply] = []
        self.requests: list[httpx2.Request] = []

    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.requests if r.content]

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        provider = HOSTS[request.url.host]  # any other address is a test failure
        with self._lock:
            self.requests.append(request)
            scripted = self.queue.pop(0) if self.queue and request.method == "POST" else None
        if isinstance(scripted, Exception):
            raise scripted
        if isinstance(scripted, httpx2.Response):
            return scripted
        if scripted:
            return scripted(request)
        bearer = request.headers.get("authorization", "").removeprefix("Bearer ")
        key = request.headers.get("x-api-key") or request.headers.get("x-goog-api-key") or bearer
        if key != GOOD_KEYS[provider]:
            return self._wrong_key(provider, key)
        if request.method == "GET":
            return httpx2.Response(200, json={"data": [], "has_more": False, "object": "list", "models": []})
        return REPLIES[provider]("This is a test reply, not a real model.")

    @staticmethod
    def _wrong_key(provider: str, key: str) -> httpx2.Response:
        """As the real services answered on 2026-12-23. The key is repeated here to prove we never pass it on."""
        if provider == "anthropic":
            problem = {"type": "authentication_error", "message": f"invalid x-api-key {key}"}
            return error(401, {"type": "error", "error": problem})
        if provider == "openai":
            message = f"Incorrect API key provided: {key}."
            return error(
                401,
                {"error": {"message": message, "type": "invalid_request_error", "code": "invalid_api_key"}},
            )
        details = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID"}]
        message = f"API key not valid: {key}"
        return error(
            400,
            {"error": {"code": 400, "message": message, "status": "INVALID_ARGUMENT", "details": details}},
        )
