from __future__ import annotations

import json
from typing import Callable, Dict, Optional, Protocol
from urllib.parse import urlparse

import httpx

from app.llm.types import LLMBadOutput, LLMTimeout, LLMUnavailable, ProviderResult, estimate_tokens

LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


class LLMProvider(Protocol):
    async def complete(self, *, purpose: str, model: str, system: str, user: str, schema: Optional[dict],
                       max_output_tokens: int, temperature: float, timeout: float) -> ProviderResult: ...


class OllamaProvider:
    """Talks to a local Ollama server. Refuses remote servers unless explicitly allowed."""

    def __init__(self, base_url: str, *, num_ctx: int, keep_alive: str, allow_remote: bool = False, transport=None):
        host = urlparse(base_url).hostname
        if host not in LOOPBACK_HOSTS and not allow_remote:
            raise ValueError("OLLAMA_BASE_URL must be a local address. Set ALLOW_REMOTE_LLM=true to override.")
        self._base_url = base_url.rstrip("/")
        self._num_ctx = num_ctx
        self._keep_alive = keep_alive
        self._transport = transport

    async def complete(self, *, purpose: str, model: str, system: str, user: str, schema: Optional[dict],
                       max_output_tokens: int, temperature: float, timeout: float) -> ProviderResult:
        payload: dict = {
            "model": model,
            "stream": False,
            "think": False,  # reasoning models would otherwise spend minutes thinking before answering
            "keep_alive": self._keep_alive,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "options": {"num_ctx": self._num_ctx, "temperature": temperature, "num_predict": max_output_tokens},
        }
        if schema is not None:
            payload["format"] = schema  # constrains the reply to the JSON schema
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout, transport=self._transport) as client:
                resp = await client.post("/api/chat", json=payload)
        except httpx.TimeoutException:
            raise LLMTimeout("The model took too long to answer.")
        except httpx.TransportError:
            raise LLMUnavailable(f"Cannot reach Ollama at {self._base_url}. Is it running? (ollama serve)")
        if resp.status_code == 404:
            raise LLMUnavailable(f"Model '{model}' is not installed. Run: ollama pull {model}")
        if resp.status_code >= 400:
            raise LLMUnavailable(f"Ollama returned HTTP {resp.status_code}.")
        try:
            data = resp.json()
        except ValueError:
            raise LLMBadOutput("Ollama sent a reply we could not read.")
        content = (data.get("message") or {}).get("content", "") or ""
        tokens_in = int(data.get("prompt_eval_count") or 0) or estimate_tokens(system + user)
        tokens_out = int(data.get("eval_count") or 0) or estimate_tokens(content)
        return ProviderResult(content, data.get("model", model), tokens_in, tokens_out)


class MockProvider:
    """Canned answers keyed by request purpose. Handlers take (system, user) and return text or a dict."""

    def __init__(self, handlers: Optional[Dict[str, Callable]] = None, default: Optional[Callable] = None):
        self.handlers = dict(handlers or {})
        self.default = default
        self.calls: list = []

    async def complete(self, *, purpose: str, model: str, system: str, user: str, schema: Optional[dict],
                       max_output_tokens: int, temperature: float, timeout: float) -> ProviderResult:
        self.calls.append({"purpose": purpose, "model": model, "system": system, "user": user, "schema": schema,
                           "max_output_tokens": max_output_tokens, "temperature": temperature})
        handler = self.handlers.get(purpose, self.default)
        if handler is None:
            raise LLMUnavailable(f"No mock response registered for '{purpose}'.")
        out = handler(system, user)
        text = out if isinstance(out, str) else json.dumps(out)
        return ProviderResult(text, model, estimate_tokens(system + user), estimate_tokens(text))


def build_provider(settings=None) -> LLMProvider:
    if settings is None:
        from app.config import settings as default_settings
        settings = default_settings
    name = settings.LLM_PROVIDER
    if name == "ollama":
        return OllamaProvider(settings.OLLAMA_BASE_URL, num_ctx=settings.OLLAMA_NUM_CTX,
                              keep_alive=settings.OLLAMA_KEEP_ALIVE, allow_remote=settings.ALLOW_REMOTE_LLM)
    if name == "mock":
        return MockProvider()
    raise LLMUnavailable(f"LLM provider '{name}' is not set up yet. Use LLM_PROVIDER=ollama.")
