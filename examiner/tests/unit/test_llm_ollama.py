# The Ollama provider against a fake server (httpx.MockTransport): request shape and failure handling.
import json

import httpx
import pytest

from app.llm.providers import MockProvider, OllamaProvider, build_provider
from app.llm.types import LLMBadOutput, LLMTimeout, LLMUnavailable


def provider(handler, **kw):
    return OllamaProvider("http://localhost:11434", num_ctx=8192, keep_alive="5m",
                          transport=httpx.MockTransport(handler), **kw)


async def call(p, **over):
    args = dict(purpose="t", model="qwen3.5:9b", system="sys", user="usr", schema=None,
                max_output_tokens=100, temperature=0.0, timeout=5)
    args.update(over)
    return await p.complete(**args)


def ok(content='{"a": 1}', **extra):
    return httpx.Response(200, json={"model": "qwen3.5:9b", "message": {"role": "assistant", "content": content},
                                     "prompt_eval_count": 42, "eval_count": 7, **extra})


@pytest.mark.asyncio
async def test_request_shape_and_token_counts():
    seen = {}

    def handler(request):
        seen["path"], seen["body"] = request.url.path, json.loads(request.content)
        return ok()

    result = await call(provider(handler), schema={"type": "object"})
    body = seen["body"]
    assert seen["path"] == "/api/chat"
    assert body["model"] == "qwen3.5:9b" and body["stream"] is False and body["keep_alive"] == "5m"
    assert body["options"] == {"num_ctx": 8192, "temperature": 0.0, "num_predict": 100}  # num_ctx is always sent
    assert body["format"] == {"type": "object"}
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert (result.text, result.input_tokens, result.output_tokens) == ('{"a": 1}', 42, 7)


@pytest.mark.asyncio
async def test_thinking_is_switched_off():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return ok()

    await call(provider(handler))
    assert seen["body"]["think"] is False


@pytest.mark.asyncio
async def test_no_schema_means_no_format_and_missing_counts_are_estimated():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"message": {"content": "hello there"}})

    result = await call(provider(handler))
    assert "format" not in seen["body"]
    assert result.input_tokens >= 1 and result.output_tokens >= 1


@pytest.mark.asyncio
async def test_missing_model_gives_the_pull_command():
    with pytest.raises(LLMUnavailable) as exc:
        await call(provider(lambda r: httpx.Response(404, json={"error": "model not found"})))
    assert "ollama pull qwen3.5:9b" in str(exc.value)


@pytest.mark.asyncio
async def test_server_down_timeout_and_server_error():
    def refuse(request):
        raise httpx.ConnectError("refused")

    def slow(request):
        raise httpx.ReadTimeout("slow")

    with pytest.raises(LLMUnavailable) as exc:
        await call(provider(refuse))
    assert "ollama serve" in str(exc.value)
    with pytest.raises(LLMTimeout):
        await call(provider(slow))
    with pytest.raises(LLMUnavailable):
        await call(provider(lambda r: httpx.Response(500, text="boom")))


@pytest.mark.asyncio
async def test_unreadable_reply_is_bad_output():
    with pytest.raises(LLMBadOutput):
        await call(provider(lambda r: httpx.Response(200, text="<html>not json</html>")))


def test_remote_servers_are_refused_unless_allowed():
    for url in ("http://example.com:11434", "http://192.168.1.20:11434"):
        with pytest.raises(ValueError):
            OllamaProvider(url, num_ctx=8192, keep_alive="5m")
        OllamaProvider(url, num_ctx=8192, keep_alive="5m", allow_remote=True)
    for url in ("http://localhost:11434", "http://127.0.0.1:11434", "http://[::1]:11434"):
        OllamaProvider(url, num_ctx=8192, keep_alive="5m")


def test_provider_factory():
    from types import SimpleNamespace
    base = dict(OLLAMA_BASE_URL="http://localhost:11434", OLLAMA_NUM_CTX=8192, OLLAMA_KEEP_ALIVE="5m", ALLOW_REMOTE_LLM=False)
    assert isinstance(build_provider(SimpleNamespace(LLM_PROVIDER="ollama", **base)), OllamaProvider)
    assert isinstance(build_provider(SimpleNamespace(LLM_PROVIDER="mock", **base)), MockProvider)
    with pytest.raises(LLMUnavailable):
        build_provider(SimpleNamespace(LLM_PROVIDER="openai", **base))
