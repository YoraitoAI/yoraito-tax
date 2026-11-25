"""Schedule D, Form 8949 and Schedule E on the IRS PDFs, tied to the 1040 and Schedule 1."""

import pytest
from pypdf import PdfReader

from yoraito_tax.calculator import calculate_full_return
from yoraito_tax.forms import fill_1040, form_1040

BROKER = {"b1": {"proceeds": 18000.0, "cost_basis": 12500.0, "payer": "Larch Brokerage"},
          "b2": {"proceeds": 9000.0, "cost_basis": 17000.0, "payer": "Larch Brokerage"}}


def _amounts(form, kind):
    return {line: e["amount"] for line, e in form["schedules"][kind]["lines"].items()}


def test_form_8949_and_schedule_d_for_1099_b_sales():
    items = [{"type": "wages", "amount": 60000},
             {"type": "long_term_gain", "amount": 5500, "source_doc_id": "b1", "description": "Long-term sales (1099-B)"},
             {"type": "short_term_gain", "amount": -8000, "source_doc_id": "b2", "description": "Short-term sales (1099-B)"},
             {"type": "capital_gain_distributions", "amount": 400, "description": "Capital gain distributions"}]
    result = calculate_full_return("single", items, [], [], tax_year=2025)
    form = form_1040(result, items, {}, BROKER)
    e = _amounts(form, "form_8949")
    assert (e["1.1.d"], e["1.1.e"], e["1.1.h"], e["1.2.h"]) == (9000, 17000, -8000, -8000)       # Part I and line 2
    assert (e["2.1.d"], e["2.1.e"], e["2.1.h"], e["2.2.h"]) == (18000, 12500, 5500, 5500)
    assert form["schedules"]["form_8949"]["texts"]["1.1.a"] == "Sales reported on Form 1099-B (Larch Brokerage)"
    d = _amounts(form, "schedule_d")
    # short -8,000; long 5,500 + distributions 400 = 5,900; net -2,100: a loss under the $3,000 limit
    assert (d["1b.h"], d["7"], d["8b.h"], d["13"], d["15"], d["16"], d["21"]) == (-8000, -8000, 5500, 400, 5900, -2100, 2100)
    assert form["lines"]["7a"]["amount"] == -2100 == result["capital_gains"]["schedule_d_line"]
    assert form["schedules"]["schedule_d"]["boxes"] == {"22": "/2"}


def test_a_gain_goes_through_the_worksheet_questions_and_a_large_loss_is_limited():
    items = [{"type": "wages", "amount": 60000},
             {"type": "long_term_gain", "amount": 5500, "source_doc_id": "b1", "description": "1099-B"}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025), items, {}, BROKER)
    assert form["schedules"]["schedule_d"]["boxes"] == {"17": "/1", "20": "/1"}
    items = [{"type": "wages", "amount": 60000},
             {"type": "short_term_gain", "amount": -8000, "source_doc_id": "b2", "description": "1099-B"}]
    form = form_1040(calculate_full_return("married_filing_separately", items, [], [], tax_year=2025), items, {}, BROKER)
    d = _amounts(form, "schedule_d")
    assert (d["16"], d["21"], form["lines"]["7a"]["amount"]) == (-8000, 1500, -1500)


def test_k1_gains_and_gains_entered_without_a_document():
    items = [{"type": "wages", "amount": 60000},
             {"type": "long_term_gain", "amount": 1450, "description": "Net long-term gain from Fern LP (K-1 box 9a)"}]
    result = calculate_full_return("single", items, [], [], tax_year=2025, short_term_gains=4000)
    form = form_1040(result, items)
    d = _amounts(form, "schedule_d")
    assert (d["12"], d["1b.h"], d["16"]) == (1450, 4000, 5450) and "5" not in d
    eight = form["schedules"]["form_8949"]
    assert eight["texts"]["1.1.a"] == "Sales entered on the return" and "1.1.d" not in eight["lines"]
    assert any("enter the proceeds and cost" in n for n in eight["to_complete"])


def test_schedule_e_rents_and_k1_rows_tie_to_schedule_1():
    items = [{"type": "wages", "amount": 50000},
             {"type": "rental", "amount": 2400, "description": "Rents from Harbor Lettings (1099-MISC box 1)"},
             {"type": "k1_ordinary_income", "amount": -2500, "description": "Ordinary business income from Fern LP (K-1 box 1)"},
             {"type": "k1_rental", "amount": 3100, "description": "Net rental real estate income from Oak LP (K-1 box 2)"}]
    result = calculate_full_return("single", items, [], [], tax_year=2025, rental_income=12000, rental_expenses=3000)
    form = form_1040(result, items)
    e = _amounts(form, "schedule_e")
    # property A: 12,000 + 2,400 rents less 3,000 expenses = 11,400; K-1: passive income 3,100, nonpassive loss 2,500
    assert (e["3.A"], e["19.A"], e["21.A"], e["26"]) == (14400, 3000, 11400, 11400)
    assert (e["28.A.i"], e["28.B.h"], e["30"], e["31"], e["32"], e["41"]) == (2500, 3100, 3100, 2500, 600, 12000)
    assert form["schedules"]["schedule_e"]["texts"]["28.A.name"] == "Ordinary business income from Fern LP"
    assert form["schedules"]["schedule_1"]["lines"]["5"]["amount"] == 12000
    assert form["lines"]["9"]["amount"] == pytest.approx(result["total_income"], abs=2)


def test_the_return_file_holds_d_8949_and_e(tmp_path):
    items = [{"type": "wages", "amount": 60000},
             {"type": "long_term_gain", "amount": 5500, "source_doc_id": "b1", "description": "1099-B"},
             {"type": "rental", "amount": 2400, "description": "Rents (1099-MISC box 1)"}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025), items, {}, BROKER)
    done = fill_1040(form, {"first_name": "Rowan", "last_name": "Example", "ssn": "400001111", "digital_assets": False,
                            "qof_disposal": False}, str(tmp_path / "r.pdf"))
    assert {"schedule_d", "form_8949", "schedule_e"} <= set(done["forms"])
    assert not any("opportunity fund" in n for n in done["to_complete"])
    values = {k: v.get("/V") for k, v in PdfReader(done["path"]).get_fields().items()}
    assert values["ScheduleD_topmostSubform[0].Page2[0].f2_1[0]"] == "5,500"                       # line 16
    assert values["ScheduleD_topmostSubform[0].Page1[0].c1_1[1]"] == "/2"                          # QOF: No
    assert values["Form8949_topmostSubform[0].Page2[0].Table_Line1_Part2[0].Row1[0].f2_06[0]"] == "18,000"
    assert values["Form8949_topmostSubform[0].Page2[0].c2_1[0]"] == "/1"                           # box D
    assert values["ScheduleE_topmostSubform[0].Page2[0].f2_78[0]"] == "2,400"                      # line 41
