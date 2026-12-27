"""1099-R box 7: code 1 puts the 10% additional tax on Schedule 2 (line 8, 2026 line 5) with its "Form 5329 not
required" box checked, unless the person says an exception applies; codes G and H tick line 4c or 5c "Rollover"."""

from unittest.mock import patch

import pytest
from pypdf import PdfReader

from test_1099_r import _1099_r, _return
from yoraito_tax.assistant import return_facts
from yoraito_tax.bulk import return_status
from yoraito_tax.calculator import calculate_full_return
from yoraito_tax.forms import CHECKBOXES, SCHEDULE_FIELDS, fill_1040, form_1040
from yoraito_tax.returns import ingest_document, stored_form_1040
from yoraito_tax.storage import TaxStore


@pytest.fixture
def store():
    s = TaxStore()
    yield s
    s.close()


def _ingest(store, path):
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        return ingest_document(store, path, "r1", 2025)


def test_code_1_adds_ten_percent_on_schedule_2_line_8(tmp_path, store):
    rid = _return(store)
    _ingest(store, _1099_r(tmp_path / "e.pdf", gross="8,000.00", taxable="6,000.00", withheld="800.00", code="1"))
    result, form = stored_form_1040(store, rid)
    assert result["early_distribution_tax"] == 600.0 and result["total_income"] == 6000   # 10% of the taxable part only
    s2 = form["schedules"]["schedule_2"]
    assert s2["lines"]["8"]["amount"] == 600 and s2["boxes"] == {"8": "/1"}
    assert s2["lines"]["21"]["amount"] == 600 and form["lines"]["23"]["amount"] == 600
    assert form["lines"]["24"]["amount"] == round(result["total_tax"])
    assert not any("5329" in t for t in form["to_complete"])
    done = fill_1040(form, {"first_name": "Carter", "last_name": "Lewis", "ssn": "400001111", "digital_assets": False},
                     str(tmp_path / "f.pdf"))
    values = {k: v.get("/V") for k, v in PdfReader(done["path"]).get_fields().items()}
    sch2 = {k: v for k, v in values.items() if k.startswith("Schedule2_")}
    assert sch2 and any(k.endswith("Page1[0].f1_19[0]") and v == "600" for k, v in sch2.items())           # line 8
    assert any(k.endswith("Line8_ReadOrder[0].c1_6[0]") and v == "/1" for k, v in sch2.items())          # its box


def test_an_exception_removes_the_tax_and_asks_for_form_5329(tmp_path, store):
    rid = _return(store)
    _ingest(store, _1099_r(tmp_path / "e.pdf", gross="8,000.00", taxable="8,000.00", code="1"))
    assert "early_distribution_exception" in return_status(store, rid)["open_questions"]
    store.set_answer(rid, "early_distribution_exception", True)
    result, form = stored_form_1040(store, rid)
    assert result["early_distribution_tax"] == 0 and "schedule_2" not in form["schedules"]
    assert any(t.startswith("Form 5329: an exception") for t in form["to_complete"])
    assert "early_distribution_exception" not in return_status(store, rid)["open_questions"]       # answered, still asked
    store.set_answer(rid, "early_distribution_exception", False)
    assert stored_form_1040(store, rid)[0]["early_distribution_tax"] == 800.0


def test_other_codes_add_no_additional_tax(tmp_path, store):
    rid = _return(store)
    _ingest(store, _1099_r(tmp_path / "n.pdf", gross="8,000.00", taxable="8,000.00", code="7"))
    result, form = stored_form_1040(store, rid)
    assert result["early_distribution_tax"] == 0 and "schedule_2" not in form["schedules"]
    assert "early_distribution_exception" not in return_status(store, rid)["open_questions"]
    assert not any("code 1" in n for n in return_facts(store, rid)["checks"])


def test_the_2026_schedule_2_uses_line_5():
    items = [{"type": "pension", "amount": 5000.0}, {"type": "early_distribution", "amount": 5000.0}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2026), items)
    s2 = form["schedules"]["schedule_2"]
    assert s2["lines"]["5"]["amount"] == 500 and s2["boxes"] == {"5": "/1"} and "8" not in s2["lines"]
    assert SCHEDULE_FIELDS["schedule_2"][2026]["boxes"]["5"].endswith("c1_6[0]")


@pytest.mark.parametrize("code,ira,box", [("G", False, "5c_rollover"), ("G", True, "4c_rollover"), ("H", True, "4c_rollover")])
def test_a_direct_rollover_ticks_the_rollover_box(tmp_path, store, code, ira, box):
    rid = _return(store)
    _ingest(store, _1099_r(tmp_path / "g.pdf", gross="20,000.00", taxable="0.00", withheld="0.00", code=code, ira=ira))
    form = stored_form_1040(store, rid)[1]
    assert form["boxes"].get(box) is True and not form["boxes"].get({"4c_rollover": "5c_rollover"}.get(box, "4c_rollover"))
    done = fill_1040(form, {"first_name": "Carter", "last_name": "Lewis", "ssn": "400001111", "digital_assets": False},
                     str(tmp_path / "f.pdf"))
    values = {k: v.get("/V") for k, v in PdfReader(done["path"]).get_fields().items()}
    field = CHECKBOXES[2025][box].removeprefix("topmostSubform[0].")
    assert any(k.endswith(field) and v == "/1" for k, v in values.items())


def test_no_rollover_box_without_code_g_or_h(tmp_path, store):
    rid = _return(store)
    _ingest(store, _1099_r(tmp_path / "q.pdf", gross="20,000.00", taxable="5,000.00", code="7"))
    assert not {"4c_rollover", "5c_rollover"} & set(stored_form_1040(store, rid)[1]["boxes"])
