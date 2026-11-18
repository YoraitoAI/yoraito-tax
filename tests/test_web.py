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
