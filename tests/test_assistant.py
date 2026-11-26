"""Yoraito AI on a tax return: facts worked out by code, the model only words them, numbers checked, no AI amounts,
names hidden from cloud models, failures reported."""

import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from yoraito_tax import ai, cli, mcp_server
from yoraito_tax.assistant import ask, return_facts, unchecked_numbers
from yoraito_tax.models import IncomeItem, TaxReturn, Taxpayer
from yoraito_tax.storage import TaxStore
from yoraito_tax.web.app import app


@pytest.fixture
def stored():
    store = TaxStore()
    store.save_taxpayer(Taxpayer(id="t1", first_name="Dana", last_name="Example", filing_status="single"))
    store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES ('y1', 2025, 'draft', now())")
    store.save_return(TaxReturn(id="r1", taxpayer_id="t1", tax_year_id="y1", filing_status="single"))
    store.save_income_item(IncomeItem(id="i1", return_id="r1", type="wages", amount=75000, description="Wages"))
    store.save_income_item(IncomeItem(id="i2", return_id="r1", type="withholding", amount=12000, description="W-2 box 2"))
    yield store
    store.close()


def test_the_facts_come_from_the_calculation(stored):
    facts = return_facts(stored, "r1")
    assert facts["totals"]["total_tax"] == 7955.0 and facts["form_1040"]["16"] == {"amount": 7955, "from": ["Tax Table"]}
    assert facts["form_1040"]["34"]["amount"] == 4045
    assert "1 income item(s) have no source document: wages." in facts["checks"]


def test_numbers_in_an_answer_are_checked_against_the_facts(stored):
    good = MagicMock(return_value="Line 24 total tax is $7,955; the refund on line 34 is $4,045.")
    done = ask(stored, "r1", "What is the refund?", llm=good, local=True)
    assert done["error"] is None and done["unchecked_numbers"] == []
    made_up = MagicMock(return_value="You could save about $1,250 with an IRA.")
    assert ask(stored, "r1", "How to save?", llm=made_up, local=True)["unchecked_numbers"] == ["$1,250"]
    assert unchecked_numbers("Line 16, 2025, 12 months", {}) == []          # line numbers, years, small counts


def test_names_are_hidden_from_a_cloud_model_and_failures_reported(stored):
    llm = MagicMock(return_value="ok")
    ask(stored, "r1", "Summarise", llm=llm, local=False)
    assert "Dana" not in llm.call_args[0][1] and "Example" not in llm.call_args[0][1]
    ask(stored, "r1", "Summarise", llm=llm, local=True)
    failing = MagicMock(side_effect=RuntimeError("timeout"))
    done = ask(stored, "r1", "Summarise", llm=failing, local=True)
    assert done["answer"] is None and done["error"] == "The model failed: timeout"
    no_model = ask(stored, "r1", "Summarise")                                 # conftest: no model set up
    assert no_model["answer"] is None and no_model["error"].startswith("No model") and no_model["facts"]["checks"]


def test_suggestions_never_carry_an_amount():
    reply = json.dumps([{"type": "charity", "description": "Gifts to charity", "schedule": "A"},
                        {"type": "solar", "description": "Worth about $3,000", "schedule": "3"}])
    with patch("yoraito_tax.ai.get_llm_call", return_value=MagicMock(return_value=reply)):
        out = ai.suggest_deductions([{"type": "self_employment", "amount": 40000}], [])
    assert {"se_retirement", "se_health", "home_office", "business_expenses", "charity"} <= {s["type"] for s in out}
    assert "solar" not in {s["type"] for s in out}                         # it came with an amount
    assert all(s["estimated_amount"] is None for s in out)
    with patch("yoraito_tax.ai.get_llm_call", return_value=MagicMock(side_effect=RuntimeError("down"))):
        out = ai.suggest_deductions([{"type": "wages", "amount": 1}], [])
    assert out[-1] == {"type": "error", "description": "Model suggestions unavailable: down", "estimated_amount": None,
                       "schedule": "", "source": "model"}


def test_explanations_figures_are_checked_against_the_years_tables():
    with patch("yoraito_tax.ai.get_llm_call", return_value=MagicMock(return_value="The 2025 standard deduction is $15,750.")):
        assert ai.explain_concept("standard deduction") == "The 2025 standard deduction is $15,750."
    with patch("yoraito_tax.ai.get_llm_call", return_value=MagicMock(return_value="It is $14,600 for single filers.")):
        assert "check before relying on them: $14,600" in ai.explain_concept("standard deduction")


def test_compliance_and_missing_documents_without_a_model():
    items = [{"type": "wages", "amount": 50000}, {"type": "interest", "amount": 300, "source_doc_id": "d1"}]
    issues = ai.check_compliance({"income_items": items})
    assert "Wages but no federal income tax withheld: check Form W-2 box 2." in issues
    assert not any("409A" in i for i in issues)
    assert ai.check_missing_documents(items, [{"id": "d1"}]) == ["Form W-2 for wages"]


def test_ask_on_every_surface(stored, capsys):
    stored.close()
    assert json.loads(mcp_server.tax_ask("r1", "refund?"))["error"].startswith("No model")
    body = TestClient(app).post("/api/ask", data={"return_id": "r1", "question": "refund?"}).json()
    assert body["facts"]["totals"]["total_tax"] == 7955.0
    cli.main(["ask", "r1", "refund?"])
    out = capsys.readouterr().out
    assert out.startswith("No model") and "Check: 1 income item(s) have no source document" in out


def test_an_amount_owed_is_a_checked_number():
    # refund_or_owed is -869.8 in the facts; "$869.80 owed" is that figure, not an invented one
    facts = {"totals": {"refund_or_owed": -869.8}}
    assert unchecked_numbers("They owe $869.80.", facts) == []
    assert unchecked_numbers("They owe $869.81.", facts) == ["$869.81"]
