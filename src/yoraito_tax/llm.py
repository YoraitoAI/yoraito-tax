"""LLM client for AI features. Reused pattern from yoraito-model-diff."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Callable

from . import ai_config

OLLAMA_URL = "http://localhost:11434"
LOCAL_HOST_HINTS = ("ollama", "localhost", "127.0.0.1")


def _timeout() -> float:
    try:
        return float(os.environ.get("YORAITO_AI_TIMEOUT", "120"))
    except ValueError:
        return 120.0


def _is_local(base_url: str) -> bool:
    return any(hint in base_url.lower() for hint in LOCAL_HOST_HINTS)


def _fetch_json(url: str, timeout: float = 2):
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read())


def _post_json(url: str, body: dict, headers: dict | None = None) -> dict:
    """A JSON POST over plain HTTP, so models work without the openai or anthropic packages."""
    request = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=_timeout()) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"{url} returned {error.code}: {detail}") from None


def list_local_models(base_url: str) -> list[str]:
    root = base_url.rstrip("/")
    ollama_root = root[:-3] if root.endswith("/v1") else root
    try:
        return [m["name"] for m in _fetch_json(f"{ollama_root}/api/tags").get("models", [])]
    except Exception:
        pass
    try:
        return [m["id"] for m in _fetch_json(f"{root}/models").get("data", [])]
    except Exception:
        return []


def llm_is_local() -> bool:
    """Whether the model get_llm_call would use runs on this machine (Ollama or a localhost URL). Anything else is
    treated as a cloud model: document text is redacted before it is sent. YORAITO_AI_REDACT=always redacts for local
    models too."""
    if os.environ.get("YORAITO_AI_REDACT", "").lower() == "always":
        return False
    env = ai_config.effective_env()
    provider = env["provider"]
    api_key = env["api_key"]
    base_url = env["base_url"]
    if provider in ("off", "none"):
        return False
    if provider == "ollama":
        return True
    if provider == "anthropic" or api_key.startswith("sk-ant-"):
        return False
    if base_url:
        return _is_local(base_url)
    if provider == "openai":
        return False
    return not api_key                       # auto with no key and no URL: the local Ollama


def describe_model() -> dict:
    """The provider/model the AI features would use; never includes the API key."""
    env = ai_config.effective_env()
    provider = env["provider"]
    api_key = env["api_key"]
    base_url = env["base_url"]
    model = env["model"]
    if provider in ("off", "none"):
        return {"configured": False}
    if provider == "auto":
        if api_key.startswith("sk-ant-"):
            provider = "anthropic"
        elif base_url and _is_local(base_url):
            provider = "ollama"
        elif api_key:
            provider = "openai"
        elif base_url:
            provider = "openai"
        else:
            try:
                _fetch_json(f"{OLLAMA_URL}/api/tags")
                provider = "ollama"
            except Exception:
                return {"configured": False}
    if provider == "anthropic":
        return {"configured": True, "provider": "anthropic", "model": model or "claude-sonnet-4-20250514", "local": False}
    if provider == "ollama":
        base_url = base_url or f"{OLLAMA_URL}/v1"
        return {"configured": True, "provider": "ollama", "model": model or (list_local_models(base_url) or ["llama3.2"])[0], "local": True}
    if provider == "openai":
        base_url = base_url or "https://api.openai.com/v1"
        return {"configured": True, "provider": "openai",
                "model": model or ("gpt-4o-mini" if not _is_local(base_url) else (list_local_models(base_url) or ["gpt-4o-mini"])[0]),
                "local": _is_local(base_url)}
    return {"configured": False}


def get_llm_call() -> Callable[[str, str], str] | None:
    env = ai_config.effective_env()
    provider = env["provider"]
    if provider in ("off", "none"):
        return None
    api_key = env["api_key"]
    base_url = env["base_url"]
    model = env["model"]

    if provider == "auto":
        if api_key.startswith("sk-ant-"):
            provider = "anthropic"
        elif base_url and _is_local(base_url):
            provider = "ollama"
        elif api_key:
            provider = "openai"
        elif base_url:
            provider = "openai"
        else:
            try:
                _fetch_json(f"{OLLAMA_URL}/api/tags")
                provider = "ollama"
            except Exception:
                return None

    if provider == "anthropic":
        return _make_anthropic_call(api_key, model or "claude-sonnet-4-20250514")
    elif provider == "ollama":
        base_url = base_url or f"{OLLAMA_URL}/v1"
        model = model or (list_local_models(base_url) or ["llama3.2"])[0]
        return _make_ollama_call(base_url, model)
    elif provider == "openai":
        base_url = base_url or "https://api.openai.com/v1"
        model = model or ("gpt-4o-mini" if not _is_local(base_url) else (list_local_models(base_url) or ["gpt-4o-mini"])[0])
        return _make_openai_call(api_key, base_url, model)
    else:
        return None


def _make_ollama_call(base_url: str, model: str):
    """Ollama's own chat API, with thinking off (a small local model otherwise spends its time reasoning)."""
    root = base_url.rstrip("/")
    root = root[:-3] if root.endswith("/v1") else root

    def llm_call(system_prompt: str, user_prompt: str) -> str:
        reply = _post_json(f"{root}/api/chat", {
            "model": model, "stream": False, "think": False, "options": {"temperature": 0.3, "num_predict": 2000},
            "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]})
        return (reply.get("message") or {}).get("content", "")
    return llm_call


def _make_openai_call(api_key: str, base_url: str, model: str):
    def llm_call(system_prompt: str, user_prompt: str) -> str:
        messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]
        try:
            from openai import OpenAI
        except ImportError:                  # plain HTTP to the OpenAI-compatible endpoint
            reply = _post_json(f"{base_url.rstrip('/')}/chat/completions",
                               {"model": model, "messages": messages, "temperature": 0.3, "max_tokens": 2000},
                               {"Authorization": f"Bearer {api_key}"} if api_key else {})
            return ((reply.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        client = OpenAI(api_key=api_key, base_url=base_url, timeout=_timeout(), max_retries=0)
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            temperature=0.3, max_tokens=2000,
        )
        return response.choices[0].message.content or ""
    return llm_call


def _make_anthropic_call(api_key: str, model: str):
    def llm_call(system_prompt: str, user_prompt: str) -> str:
        try:
            from anthropic import Anthropic
        except ImportError:                  # plain HTTP to the Messages API
            reply = _post_json("https://api.anthropic.com/v1/messages",
                               {"model": model, "max_tokens": 2000, "system": system_prompt,
                                "messages": [{"role": "user", "content": user_prompt}]},
                               {"x-api-key": api_key, "anthropic-version": "2023-06-01"})
            return "".join(block.get("text", "") for block in reply.get("content", []) if block.get("type") == "text")
        client = Anthropic(api_key=api_key, timeout=_timeout(), max_retries=0)
        response = client.messages.create(
            model=model, max_tokens=2000, system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        return response.content[0].text if response.content else ""
    return llm_call


def check_llm_available() -> dict:
    result = {"openai": False, "anthropic": False, "ollama": False, "ollama_models": [], "configured": False}
    try:
        import openai  # noqa: F401  (only checks that it is installed)
        result["openai"] = True
    except ImportError:
        pass
    try:
        import anthropic  # noqa: F401  (only checks that it is installed)
        result["anthropic"] = True
    except ImportError:
        pass
    models = list_local_models(OLLAMA_URL)
    result["ollama"] = bool(models)
    result["ollama_models"] = models
    result["configured"] = get_llm_call() is not None
    return result
