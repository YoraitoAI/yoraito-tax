"""All PRD document types: box labels for 1099-MISC/G/R/B, 1098/-E/-T, SSA-1099 and K-1; what each gives the return;
the Social Security Benefits Worksheet; 1099-B and K-1 gains through Schedule D."""

import pytest
from reportlab.pdfgen import canvas

from yoraito_tax.calculator import calculate_full_return, taxable_social_security
from yoraito_tax.extract import extract_boxes
from yoraito_tax.forms import form_1040
from yoraito_tax.ingest import deductions_from_document, items_from_document
from yoraito_tax.parser import detect_document_type, parse_pdf


def _form(path, title, boxes, extra=()):
    """A one-page form: the title, then each box's label with its amount below it."""
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.setFont("Helvetica", 7)
    c.drawString(40, 770, title)
    for n, (label, value) in enumerate(boxes):
        x, y = (40 if n % 2 == 0 else 320), 730 - (n // 2) * 40
        c.drawString(x, y, label)
        c.drawString(x + 5, y - 11, value)
    for n, line in enumerate(extra):
        c.drawString(40, 300 - 12 * n, line)
    c.save()
    return str(path)


CASES = [
    ("1099_misc", "Form 1099-MISC Miscellaneous Information 2025",
     [("1 Rents", "14,400.00"), ("2 Royalties", "800.00"), ("3 Other income", "650.00"),
      ("4 Federal income tax withheld", "100.00")],
     {"rents": 14400.0, "royalties": 800.0, "other_income": 650.0, "federal_withheld": 100.0}),
    ("1099_g", "Form 1099-G Certain Government Payments 2025",
     [("1 Unemployment compensation", "6,200.00"), ("2 State or local income tax refunds, credits, or offsets", "310.00"),
      ("4 Federal income tax withheld", "620.00")],
     {"unemployment": 6200.0, "state_refund": 310.0, "federal_withheld": 620.0}),
    ("1099_r", "Form 1099-R Distributions From Pensions, Annuities, Retirement 2025",
     [("1 Gross distribution", "30,000.00"), ("2a Taxable amount", "30,000.00"),
      ("4 Federal income tax withheld", "3,000.00")],
     {"gross_distribution": 30000.0, "taxable_amount": 30000.0, "federal_withheld": 3000.0}),
    ("1099_b", "Form 1099-B Proceeds From Broker and Barter Exchange Transactions 2025",
     [("1d Proceeds", "18,000.00"), ("1e Cost or other basis", "12,500.00")],
     {"proceeds": 18000.0, "cost_basis": 12500.0}),
    ("1098", "Form 1098 Mortgage Interest Statement 2025",
     [("1 Mortgage interest received from payer(s)/borrower(s)", "11,250.00"),
      ("2 Outstanding mortgage principal", "310,000.00"), ("6 Points paid on purchase of principal residence", "1,200.00")],
     {"mortgage_interest": 11250.0, "outstanding_principal": 310000.0, "points": 1200.0}),
    ("1098_e", "Form 1098-E Student Loan Interest Statement 2025",
     [("1 Student loan interest received by lender", "1,840.00")], {"student_loan_interest": 1840.0}),
    ("1098_t", "Form 1098-T Tuition Statement 2025",
     [("1 Payments received for qualified tuition and related expenses", "9,200.00"),
      ("5 Scholarships or grants", "2,000.00")], {"tuition_payments": 9200.0, "scholarships": 2000.0}),
    ("ssa_1099", "Form SSA-1099 Social Security Benefit Statement 2025",
     [("3 Benefits Paid in 2025", "24,600.00"), ("4 Benefits Repaid to SSA in 2025", "600.00"),
      ("5 Net Benefits for 2025 (Box 3 minus Box 4)", "24,000.00"),
      ("6 Voluntary Federal Income Tax Withheld", "1,200.00")],
     {"benefits_paid": 24600.0, "benefits_repaid": 600.0, "net_benefits": 24000.0, "federal_withheld": 1200.0}),
    ("k1", "Schedule K-1 (Form 1065) Partner's Share of Income, Deductions, Credits 2025",
     [("1 Ordinary business income (loss)", "(2,500)"), ("2 Net rental real estate income (loss)", "3,100"),
      ("5 Interest income", "220"), ("9a Net long-term capital gain (loss)", "1,450")],
     {"ordinary_business_income": -2500.0, "net_rental_income": 3100.0, "interest": 220.0, "long_term_gain": 1450.0}),
]


@pytest.mark.parametrize("doc_type,title,boxes,expected", CASES, ids=[c[0] for c in CASES])
def test_each_document_type_is_typed_and_read_by_its_box_labels(tmp_path, doc_type, title, boxes, expected):
    path = _form(tmp_path / f"{doc_type}.pdf", title, boxes)
    assert detect_document_type(title) == doc_type
    found = extract_boxes(path, doc_type)
    assert {f: v["value"] for f, v in found.items() if f in expected} == expected
    assert all(v["quote"] and v["page"] == 1 for v in found.values())


def test_a_year_beside_a_label_is_not_an_amount(tmp_path):
    path = _form(tmp_path / "ssa.pdf", "Form SSA-1099 Social Security Benefit Statement",
                 [("5 Net Benefits for 2025", "")], extra=())
    assert "net_benefits" not in extract_boxes(path, "ssa_1099")


def test_what_each_document_gives_the_return():
    kinds = lambda data: sorted((i.type, i.amount) for i in items_from_document(data, "r", "d"))
    assert kinds({"rents": 14400.0, "royalties": 800.0, "other_income": 650.0, "federal_withheld": 100.0}) == [
        ("other", 650.0), ("rental", 14400.0), ("royalties", 800.0), ("withholding", 100.0)]
    assert kinds({"unemployment": 6200.0, "state_refund": 310.0}) == [("unemployment", 6200.0)]   # refund: see note
    assert kinds({"gross_distribution": 30000.0, "taxable_amount": 30000.0}) == [("pension", 30000.0),
                                                                                      ("pension_gross", 30000.0)]   # gross: line 5a only
    assert kinds({"net_benefits": 24000.0, "federal_withheld": 1200.0}) == [("social_security", 24000.0),
                                                                           ("withholding", 1200.0)]
    assert kinds({"proceeds": 18000.0, "cost_basis": 12500.0}) == []                    # term unknown: no gain yet
    assert kinds({"proceeds": 18000.0, "cost_basis": 12500.0, "_term": "long"}) == [("long_term_gain", 5500.0)]
    assert kinds({"ordinary_business_income": -2500.0, "net_rental_income": 3100.0, "interest": 220.0}) == [
        ("interest", 220.0), ("k1_ordinary_income", -2500.0), ("k1_rental", 3100.0)]
    deductions = deductions_from_document({"mortgage_interest": 11250.0, "points": 1200.0, "student_loan_interest": 1840.0,
                                           "tuition_payments": 9200.0, "scholarships": 2000.0}, "r", "d")
    assert sorted((d.type, d.amount, d.schedule) for d in deductions) == [
        ("mortgage_interest", 11250.0, "A"), ("mortgage_points", 1200.0, "A"), ("qualified_tuition", 9200.0, "8863"),
        ("scholarships", 2000.0, "8863"), ("student_loan_interest", 1840.0, "1")]


def test_1099_b_term_from_the_statement(tmp_path):
    from unittest.mock import patch
    path = _form(tmp_path / "b.pdf", "Form 1099-B Proceeds From Broker 2025",
                 [("1d Proceeds", "18,000.00"), ("1e Cost or other basis", "12,500.00")],
                 extra=["Short-term transactions for which basis is reported to the IRS"])
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        _, data = parse_pdf(path)
    assert data["_term"] == "short"
    assert [(i.type, i.amount) for i in items_from_document(data, "r", "d")] == [("short_term_gain", 5500.0)]


@pytest.mark.parametrize("benefits,other,status,apart,expected", [
    (20000, 10000, "single", False, 0.0),                    # provisional 20,000 under $25,000
    (24000, 20000, "single", False, 3500.0),                 # 32,000: half of the 7,000 over $25,000
    (30000, 50000, "married_filing_jointly", False, 23850.0),  # 6,000 + 85% x 21,000
    (30000, 100000, "single", False, 25500.0),               # capped at 85% of the benefits
    (20000, 10000, "married_filing_separately", False, 17000.0),  # no base amount: 85%
    (20000, 10000, "married_filing_separately", True, 0.0),       # lived apart: the single amounts
])
def test_social_security_benefits_worksheet(benefits, other, status, apart, expected):
    assert taxable_social_security(benefits, other, status, apart)["taxable"] == pytest.approx(expected)


def test_social_security_on_the_return_and_the_form():
    items = [{"type": "pension", "amount": 30000}, {"type": "social_security", "amount": 24000},
             {"type": "withholding", "amount": 1200, "source_doc_id": "s"}]
    result = calculate_full_return("single", items, [], [], tax_year=2025)
    # provisional 30,000 + 12,000 = 42,000: 4,500 + 85% x 8,000 = 11,300 taxable
    assert result["social_security"]["taxable"] == pytest.approx(11300) and result["total_income"] == pytest.approx(41300)
    form = form_1040(result, items, {"s": "ssa_1099"})
    lines = {l: e["amount"] for l, e in form["lines"].items()}
    assert (lines["5b"], lines["6a"], lines["6b"], lines["9"], lines["25b"]) == (30000, 24000, 11300, 41300, 1200)
    assert form["lines"]["6b"]["from"] == ["Social Security Benefits Worksheet (1040 instructions, line 6b)"]


def test_gains_from_1099_b_and_k1_go_through_schedule_d_once():
    items = [{"type": "wages", "amount": 50000}, {"type": "long_term_gain", "amount": 5500},
             {"type": "short_term_gain", "amount": -1200}]
    result = calculate_full_return("single", items, [], [], tax_year=2025)
    assert result["capital_gains"]["schedule_d_line"] == pytest.approx(4300)
    assert result["total_income"] == pytest.approx(54300)              # wages + Schedule D, the items not added again
    lines = {l: e["amount"] for l, e in form_1040(result, items)["lines"].items()}
    assert (lines["7a"], lines["9"]) == (4300, 54300) and "8" not in lines


def test_rents_and_k1_income_on_schedule_1_line_5():
    items = [{"type": "wages", "amount": 40000}, {"type": "rental", "amount": 14400, "description": "Rents"},
             {"type": "k1_ordinary_income", "amount": -2500, "description": "K-1 box 1"}]
    result = calculate_full_return("single", items, [], [], tax_year=2025)
    form = form_1040(result, items)
    assert form["schedules"]["schedule_1"]["lines"]["5"]["amount"] == 11900
    assert form["lines"]["9"]["amount"] == 51900 == result["total_income"]
    assert any(n.startswith("Schedule E") for n in form["to_complete"])
    assert result["rental_nii"] == pytest.approx(14400)
