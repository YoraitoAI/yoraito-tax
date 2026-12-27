"""Form 1099-R: box 7's code and the IRA/SEP/SIMPLE box are read; an IRA goes on 1040 line 4, anything else on line 5;
the gross distribution goes on 4a or 5a when it differs from the taxable part; a blank box 2a is proposed from box 1
(never counted until a person accepts it) and flagged, as is an early distribution (code 1)."""

from unittest.mock import patch

import pytest
from reportlab.pdfgen import canvas

from yoraito_tax.assistant import return_facts
from yoraito_tax.extract import extract_boxes
from yoraito_tax.models import TaxReturn, Taxpayer
from yoraito_tax.parser import parse_pdf
from yoraito_tax.returns import ingest_document, review_document, stored_form_1040
from yoraito_tax.storage import TaxStore


def _1099_r(path, gross="20,300", taxable="10,300", withheld="2,555", code="G", ira=False, fillable=False):
    """A Form 1099-R laid out like the IRS form: "$" printed in each amount box, box 7's label over two lines."""
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.setFont("Helvetica", 6)
    c.drawString(40, 770, "Form 1099-R Distributions From Pensions, Annuities, Retirement 2025")
    c.drawString(40, 750, "PAYER'S name  Jubilee Retirement Fund")
    c.drawString(300, 750, "1 Gross distribution")
    c.drawString(300, 720, "2a Taxable amount")
    c.drawString(410, 690, "4 Federal income tax")
    c.drawString(410, 684, "withheld")
    c.drawString(300, 640, "7 Distribution")
    c.drawString(300, 634, "code(s)")
    c.drawString(370, 640, "IRA/")
    c.drawString(370, 634, "SEP/")
    c.drawString(370, 628, "SIMPLE")
    c.setFont("Helvetica", 10)
    for x, y in ((300, 736), (300, 706), (410, 670)):
        c.drawString(x, y, "$")
    for x, y, value in ((310, 736, gross), (310, 706, taxable), (420, 670, withheld)):
        if value is not None:
            c.drawString(x, y, value)
    if fillable:
        c.acroForm.textfield(name="code", value=code, x=300, y=612, width=60, height=12, borderWidth=0, fontSize=10)
        c.acroForm.checkbox(name="ira", x=374, y=612, size=10, checked=ira, buttonStyle="cross")
    else:
        c.drawString(310, 618, code)
        if ira:
            c.drawString(375, 616, "X")
    c.save()
    return str(path)


@pytest.fixture
def store():
    s = TaxStore()
    yield s
    s.close()


def _return(store, tid="r1"):
    import uuid
    from datetime import datetime
    store.save_taxpayer(Taxpayer(id=tid, first_name="Carter", last_name="Lewis", filing_status="single"))
    year = store.conn.execute("SELECT id FROM tax_years WHERE year = 2025").fetchone()
    if not year:
        year = (uuid.uuid4().hex[:8],)
        store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES (?, ?, ?, ?)",
                           [year[0], 2025, "draft", datetime.now().isoformat()])
    store.save_return(TaxReturn(id=f"ret-{tid}", taxpayer_id=tid, tax_year_id=year[0], filing_status="single"))
    return f"ret-{tid}"


@pytest.mark.parametrize("fillable", [False, True])
def test_box_7_code_and_the_ira_box_are_read(tmp_path, fillable):
    found = extract_boxes(_1099_r(tmp_path / "r.pdf", code="7", ira=True, fillable=fillable), "1099_r")
    assert (found["distribution_code"]["value"], found["ira_sep_simple"]["value"]) == ("7", True)
    plain = extract_boxes(_1099_r(tmp_path / "p.pdf", code="1B", fillable=fillable), "1099_r")
    assert plain["distribution_code"]["value"] == "1B" and "ira_sep_simple" not in plain    # not ticked: nothing


def test_a_printed_zero_is_an_amount(tmp_path):
    found = extract_boxes(_1099_r(tmp_path / "q.pdf", gross="35,800", taxable="0", withheld="0", code="Q"), "1099_r")
    assert (found["taxable_amount"]["value"], found["federal_withheld"]["value"]) == (0.0, 0.0)


def test_lines_4_and_5_take_the_taxable_part_and_the_gross_when_it_differs(tmp_path, store):
    rid = _return(store)
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        ingest_document(store, _1099_r(tmp_path / "g.pdf"), "r1", 2025)                       # 20,300 / 10,300, G
        ingest_document(store, _1099_r(tmp_path / "q.pdf", gross="35,800", taxable="0", withheld="0", code="Q"),
                        "r1", 2025)
        ingest_document(store, _1099_r(tmp_path / "i.pdf", gross="5,000.00", taxable="5,000.00", withheld="500.00",
                                       code="7", ira=True), "r1", 2025)                    # fully taxable IRA
    result, form = stored_form_1040(store, rid)
    line = lambda n: form["lines"].get(n, {}).get("amount")
    assert (line("5a"), line("5b")) == (56100, 10300)        # gross of both pensions; the Roth distribution is not taxed
    assert (line("4a"), line("4b")) == (None, 5000)          # fully taxable: 4b alone
    assert result["total_income"] == 15300                    # the gross distributions are not income


def test_a_blank_box_2a_is_proposed_from_box_1_and_flagged(tmp_path, store):
    rid = _return(store)
    blank = _1099_r(tmp_path / "b.pdf", gross="12,000.00", taxable=None, withheld="1,200.00", code="7")
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        _, data = parse_pdf(blank)
        assert data["_proposed"]["taxable_amount"]["value"] == 12000.0 and "taxable_amount" not in data
        rollover = parse_pdf(_1099_r(tmp_path / "r.pdf", gross="12,000.00", taxable=None, code="G"))[1]
        assert "taxable_amount" not in rollover.get("_proposed", {})          # a direct rollover is not proposed
        done = ingest_document(store, blank, "r1", 2025)
    assert stored_form_1040(store, rid)[1]["lines"].get("5b") is None         # not counted until accepted
    assert any("box 2a is blank" in n for n in return_facts(store, rid)["checks"])
    review_document(store, done["doc_id"], accept=["taxable_amount"])
    assert stored_form_1040(store, rid)[1]["lines"]["5b"]["amount"] == 12000


def test_an_early_distribution_is_flagged(tmp_path, store):
    rid = _return(store)
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        ingest_document(store, _1099_r(tmp_path / "e.pdf", gross="8,000.00", taxable="8,000.00", code="1"), "r1", 2025)
    assert any("code 1, an early distribution" in n for n in return_facts(store, rid)["checks"])
