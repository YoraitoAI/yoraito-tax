"""Tests for yoraito-tax web app."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from fastapi.testclient import TestClient
from yoraito_tax.web.app import app

client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


def test_index_page():
    response = client.get("/")
    assert response.status_code == 200
    assert "yoraito-tax" in response.text


def test_create_taxpayer():
    response = client.post("/api/taxpayer", data={"first_name": "John", "last_name": "Doe", "filing_status": "single"})
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "John Doe"
    assert "id" in data


def test_explain():
    response = client.post("/api/explain", data={"concept": "standard deduction"})
    assert response.status_code == 200
    data = response.json()
    assert "explanation" in data


def test_ai_settings_can_be_saved_and_never_return_the_key():
    r = client.get("/api/ai/settings")
    assert r.status_code == 200 and r.json()["configured"] is False
    assert client.post("/api/ai/settings", json={"provider": "openai"}).status_code == 400
    saved = client.post("/api/ai/settings", json={"provider": "openai", "api_key": "sk-test-secret", "model": "gpt-4o-mini"})
    assert saved.status_code == 200 and saved.json()["configured"] is True
    assert "sk-test-secret" not in saved.text
    status = client.get("/api/ai/status").json()
    assert status["provider"] == "openai" and status["active_provider"] == "openai"
    assert status["api_key_saved"] is True and "sk-test-secret" not in str(status)
    from yoraito_tax.llm import get_llm_call
    assert get_llm_call() is not None
    off = client.post("/api/ai/settings", json={"provider": "off"}).json()
    assert off["configured"] is False and get_llm_call() is None
    assert client.post("/api/ai/settings", json={"provider": "auto", "base_url": "not a url"}).status_code == 400


def test_local_ollama_settings_need_no_key():
    saved = client.post("/api/ai/settings", json={"provider": "ollama", "base_url": "http://localhost:11434/v1", "model": "llama3.2"})
    assert saved.status_code == 200 and saved.json()["configured"] is True and saved.json()["api_key_saved"] is False
