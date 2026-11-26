"""Models without the openai or anthropic packages: Ollama over its own chat API (thinking off), OpenAI-compatible
and Anthropic endpoints over plain HTTP."""

import builtins
import json
from unittest.mock import patch

from yoraito_tax import llm

real_import = builtins.__import__


def _no_sdks(name, *args, **kwargs):
    if name in ("openai", "anthropic"):
        raise ImportError(name)
    return real_import(name, *args, **kwargs)


class _Reply:
    def __init__(self, body):
        self.body = json.dumps(body).encode()

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _capture(reply):
    sent = {}

    def fake(request, timeout=None):
        sent["url"], sent["body"], sent["headers"] = request.full_url, json.loads(request.data), dict(request.headers)
        return _Reply(reply)
    return sent, fake


def test_ollama_uses_its_chat_api_with_thinking_off(monkeypatch):
    monkeypatch.setenv("YORAITO_AI_PROVIDER", "ollama")
    monkeypatch.setenv("YORAITO_AI_MODEL", "qwen3.5:4b")
    sent, fake = _capture({"message": {"content": "answer"}})
    with patch("urllib.request.urlopen", fake):
        assert llm.get_llm_call()("system", "question") == "answer"
    assert sent["url"] == "http://localhost:11434/api/chat"
    assert sent["body"]["think"] is False and sent["body"]["model"] == "qwen3.5:4b"
    assert sent["body"]["messages"][1] == {"role": "user", "content": "question"}


def test_openai_compatible_without_the_package(monkeypatch):
    monkeypatch.setenv("YORAITO_AI_PROVIDER", "openai")
    monkeypatch.setenv("YORAITO_AI_API_KEY", "key-1")
    monkeypatch.setenv("YORAITO_AI_BASE_URL", "https://models.example/v1")
    monkeypatch.setenv("YORAITO_AI_MODEL", "m")
    sent, fake = _capture({"choices": [{"message": {"content": "ok"}}]})
    with patch("builtins.__import__", _no_sdks), patch("urllib.request.urlopen", fake):
        assert llm.get_llm_call()("s", "u") == "ok"
    assert sent["url"] == "https://models.example/v1/chat/completions"
    assert sent["headers"]["Authorization"] == "Bearer key-1"


def test_anthropic_without_the_package(monkeypatch):
    monkeypatch.setenv("YORAITO_AI_PROVIDER", "anthropic")
    monkeypatch.setenv("YORAITO_AI_API_KEY", "sk-ant-test")
    sent, fake = _capture({"content": [{"type": "text", "text": "hello"}]})
    with patch("builtins.__import__", _no_sdks), patch("urllib.request.urlopen", fake):
        assert llm.get_llm_call()("s", "u") == "hello"
    assert sent["url"] == "https://api.anthropic.com/v1/messages"
    assert sent["headers"]["X-api-key"] == "sk-ant-test"
