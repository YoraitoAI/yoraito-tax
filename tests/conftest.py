"""Every test gets its own data folder and no AI model.

Without this, tests wrote to the user's ~/.yoraito/tax, and the "no LLM" tests asked whatever model was running on the
machine (Ollama is found by itself), so their results depended on that model. A test that needs a model replaces
get_llm_call itself.
"""

import pytest


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    home = tmp_path / "yoraito-home"
    monkeypatch.setenv("YORAITO_HOME", str(home))
    monkeypatch.setenv("YORAITO_AI_PROVIDER", "none")
    for name in ("YORAITO_AI_API_KEY", "YORAITO_AI_BASE_URL", "YORAITO_AI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    return home
