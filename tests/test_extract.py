"""Extraction without a model: values under the IRS box labels, with quotes; a model's values only as checked
proposals; redaction before a cloud model; no text cut off."""

import json
from unittest.mock import MagicMock, patch

import pytest
from reportlab.pdfgen import canvas

from yoraito_tax.extract import chunks, extract_boxes, model_proposals, redact
from yoraito_tax.ingest import items_from_document
from yoraito_tax.llm import llm_is_local
from yoraito_tax.parser import detect_document_type, parse_pdf


def _w2(path, fillable=False):
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.setFont("Helvetica", 7)
    c.drawString(40, 760, "Form W-2 Wage and Tax Statement 2025")
    c.drawString(40, 740, "a Employee's social security number")
    c.drawString(40, 730, "400-00-1234")
    c.drawString(40, 710, "b Employer identification number (EIN)")
    c.drawString(40, 700, "12-3456789")
    c.drawString(300, 710, "1 Wages, tips, other compensation")
    c.drawString(450, 710, "2 Federal income tax withheld")
    c.drawString(300, 680, "3 Social security wages")
    c.drawString(450, 680, "4 Social security tax withheld")
    c.drawString(300, 650, "5 Medicare wages and tips")
    c.drawString(450, 650, "6 Medicare tax withheld")
    c.drawString(40, 620, "e Employee's first name and initial  Dana Example")
    values = {(305, 699): "75,000.00", (455, 699): "12,000.00", (305, 669): "75,000.00", (455, 669): "4,650.00",
              (305, 639): "75,000.00", (455, 639): "1,087.50"}
    for i, ((x, y), v) in enumerate(values.items()):
        if fillable:
            c.acroForm.textfield(name=f"box{i}", value=v, x=x, y=y - 3, width=90, height=10, borderWidth=0,
                                 fontSize=7)
        else:
            c.drawString(x, y, v)
    c.save()
    return str(path)


def _1099_int(path, interest_printed=True):
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.setFont("Helvetica", 7)
    c.drawString(40, 760, "Form 1099-INT Interest Income 2025")
    c.drawString(40, 740, "PAYER'S name  Harbor Bank")
    c.drawString(300, 740, "1 Interest income")
    if interest_printed:
        c.drawString(380, 740, "1,234.56")
    c.drawString(300, 720, "4 Federal income tax withheld")
    c.drawString(420, 720, "120.00")
    c.drawString(40, 700, "Box 1 shows taxable interest of $1,234.56 paid to you")
    c.save()
    return str(path)


def test_printed_w2_boxes_with_quotes(tmp_path):
    found = extract_boxes(_w2(tmp_path / "w2.pdf"), "w2")
    assert {f: v["value"] for f, v in found.items()} == {
        "wages": 75000.0, "federal_withheld": 12000.0, "ss_wages": 75000.0, "ss_withheld": 4650.0,
        "medicare_wages": 75000.0, "medicare_withheld": 1087.5, "employer_ein": "12-3456789"}
    assert found["wages"] == {"value": 75000.0, "quote": "1 Wages, tips, other compensation 75,000.00", "page": 1,
                              "method": "text"}


def test_fillable_w2_values_are_read_from_the_fields(tmp_path):
    found = extract_boxes(_w2(tmp_path / "w2f.pdf", fillable=True), "w2")
    assert (found["wages"]["value"], found["wages"]["method"]) == (75000.0, "form_field")
    assert found["medicare_withheld"]["value"] == 1087.5


def test_value_on_the_same_line_and_box_numbers_are_not_amounts(tmp_path):
    found = extract_boxes(_1099_int(tmp_path / "int.pdf"), "1099_int")
    assert (found["interest"]["value"], found["federal_withheld"]["value"]) == (1234.56, 120.0)
    assert found["interest"]["quote"] == "1 Interest income 1,234.56"   # not the title "Interest Income 2025"


def test_detection_uses_form_titles():
    assert detect_document_type("Form W-2 Wage and Tax Statement\\nState unemployment insurance") == "w2"
    assert detect_document_type("Form W-2 Wage and Tax Statement\\nstudent loan repayment benefit") == "w2"
    assert detect_document_type("Form 1098-E Student Loan Interest Statement") == "1098_e"
    assert detect_document_type("Form 1099-G Certain Government Payments") == "1099_g"


def test_a_proposal_needs_a_quote_from_the_document_that_shows_the_number():
    text = "Form W-2\\nWages, tips, other compensation 75,000.00\\nFederal income tax withheld 12,000.00\\n"
    llm = MagicMock(return_value=json.dumps({
        "wages": {"value": 75000, "quote": "Wages, tips, other compensation 75,000.00"},
        "federal_withheld": {"value": 9999, "quote": "Federal income tax withheld 12,000.00"},      # wrong number
        "ss_wages": {"value": 75000, "quote": "Social security wages 75,000.00"}}))               # not in the text
    result = model_proposals(text, "w2", llm, local=True)
    assert list(result["proposed"]) == ["wages"]
    assert sorted(result["rejected"]) == ["federal_withheld", "ss_wages"]


def test_text_is_redacted_before_a_cloud_model_and_not_for_a_local_one():
    text = "Employee Dana Example SSN 400-00-1234 Employer EIN 12-3456789\\nWages 75,000.00\\n"
    llm = MagicMock(return_value="{}")
    model_proposals(text, "w2", llm, local=False, names=["Dana Example"])
    sent = llm.call_args[0][1]
    assert "400-00-1234" not in sent and "12-3456789" not in sent and "Dana Example" not in sent
    assert "[SSN]" in sent and "[EIN]" in sent and "[NAME]" in sent and "75,000.00" in sent
    model_proposals(text, "w2", llm, local=True, names=["Dana Example"])
    assert "400-00-1234" in llm.call_args[0][1]
    assert redact("SSN 400001234, ID 12-3456789") == "SSN [SSN], ID [EIN]"


def test_long_text_is_sent_in_chunks_and_nothing_is_dropped():
    text = "".join(f"Line {n}: amount {n * 10:,}.00\\n" for n in range(3000))           # about 90,000 characters
    pieces = chunks(text, 6000)
    assert "".join(pieces) == text and all(len(p) <= 6000 for p in pieces) and len(pieces) > 10
    llm = MagicMock(return_value="{}")
    assert model_proposals(text, "w2", llm, local=True)["chunks"] == len(pieces) == llm.call_count


@pytest.mark.parametrize("env,local", [
    ({"YORAITO_AI_PROVIDER": "ollama"}, True),
    ({"YORAITO_AI_PROVIDER": "auto", "YORAITO_AI_BASE_URL": "http://localhost:11434/v1"}, True),
    ({"YORAITO_AI_PROVIDER": "auto", "YORAITO_AI_API_KEY": "sk-ant-x"}, False),
    ({"YORAITO_AI_PROVIDER": "openai", "YORAITO_AI_API_KEY": "sk-x"}, False),
    ({"YORAITO_AI_PROVIDER": "ollama", "YORAITO_AI_REDACT": "always"}, False),
])
def test_which_models_are_local(monkeypatch, env, local):
    for key in ("YORAITO_AI_PROVIDER", "YORAITO_AI_API_KEY", "YORAITO_AI_BASE_URL", "YORAITO_AI_REDACT"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert llm_is_local() is local


def test_parse_pdf_keeps_model_values_as_proposals_until_confirmed(tmp_path):
    path = _1099_int(tmp_path / "int.pdf", interest_printed=False)
    llm = MagicMock(return_value=json.dumps({"interest": {"value": 1234.56,
                                                          "quote": "taxable interest of $1,234.56"}}))
    with patch("yoraito_tax.parser.get_llm_call", return_value=llm), \
            patch("yoraito_tax.llm.llm_is_local", return_value=False):
        doc_type, data = parse_pdf(path, names=["Harbor Bank"])
    assert doc_type == "1099_int"
    assert "interest" not in data and data["federal_withheld"] == 120.0
    assert data["_proposed"]["interest"] == {"value": 1234.56, "quote": "taxable interest of $1,234.56", "chunk": 1,
                                             "method": "model"}
    assert data["_model"]["redacted"] is True and "Harbor Bank" not in llm.call_args[0][1]
    kinds = lambda items: sorted((i.type, i.amount) for i in items)
    assert kinds(items_from_document(data, "r", "d")) == [("withholding", 120.0)]
    assert kinds(items_from_document(data, "r", "d", accept_proposals=["interest"])) == \
        [("interest", 1234.56), ("withholding", 120.0)]


def test_parse_pdf_without_a_model_uses_only_the_boxes(tmp_path):
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        doc_type, data = parse_pdf(_w2(tmp_path / "w2.pdf"))
    assert doc_type == "w2" and data["wages"] == 75000.0 and data["_sources"]["wages"]["page"] == 1
    assert "_proposed" not in data
    items = items_from_document(data, "r", "d")
    assert sorted((i.type, i.amount) for i in items) == [
        ("medicare_wages", 75000.0), ("social_security_wages", 75000.0), ("wages", 75000.0), ("withholding", 12000.0)]
