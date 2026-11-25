"""Data models for yoraito-tax."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Optional


class FilingStatus(str, Enum):
    SINGLE = "single"
    MFJ = "married_filing_jointly"
    MFS = "married_filing_separately"
    HOH = "head_of_household"
    QSS = "qualifying_surviving_spouse"


class DocumentType(str, Enum):
    W2 = "w2"
    FORM_1099_INT = "1099_int"
    FORM_1099_DIV = "1099_div"
    FORM_1099_NEC = "1099_nec"
    FORM_1099_MISC = "1099_misc"
    FORM_1099_G = "1099_g"
    FORM_1099_R = "1099_r"
    FORM_1098 = "1098"
    FORM_1098_E = "1098_e"
    K1 = "k1"
    FORM_1099_B = "1099_b"
    FORM_1098_T = "1098_t"
    SSA_1099 = "ssa_1099"
    OTHER = "other"


class ReturnStatus(str, Enum):
    DRAFT = "draft"
    REVIEW = "review"
    FILED = "filed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class SubmissionType(str, Enum):
    PAPER = "paper"
    EFILE = "efile"


@dataclass
class Taxpayer:
    id: str
    ssn_encrypted: str = ""
    first_name: str = ""
    last_name: str = ""
    address: str = ""
    city: str = ""
    state: str = ""
    zip_code: str = ""
    filing_status: FilingStatus = FilingStatus.SINGLE
    created_at: str = ""


@dataclass
class Dependent:
    id: str
    taxpayer_id: str
    first_name: str = ""
    last_name: str = ""
    ssn_encrypted: str = ""
    relationship: str = ""
    date_of_birth: str = ""
    months_lived: int = 12
    is_student: bool = False
    is_disabled: bool = False


@dataclass
class TaxYear:
    id: str
    year: int = 0
    status: str = "draft"
    created_at: str = ""


@dataclass
class TaxReturn:
    id: str
    taxpayer_id: str
    tax_year_id: str
    filing_status: FilingStatus = FilingStatus.SINGLE
    status: ReturnStatus = ReturnStatus.DRAFT
    created_at: str = ""
    submitted_at: str = ""
    irs_ack_number: str = ""
    pdf_path: str = ""
    evidence_hash: str = ""


@dataclass
class Document:
    id: str
    taxpayer_id: str
    tax_year_id: str
    type: DocumentType = DocumentType.OTHER
    file_path: str = ""
    extracted_data: dict = field(default_factory=dict)
    uploaded_at: str = ""


@dataclass
class IncomeItem:
    id: str
    return_id: str
    type: str = ""  # wages, interest, dividends, capital_gains, etc.
    source_doc_id: str | None = None
    amount: float = 0.0
    description: str = ""
    schedule: str = ""


@dataclass
class Deduction:
    id: str
    return_id: str
    type: str = ""  # standard, medical, salt, mortgage, charitable, etc.
    amount: float = 0.0
    schedule: str = ""
    source_doc_id: str | None = None


@dataclass
class TaxCredit:
    id: str
    return_id: str
    type: str = ""  # ctc, eitc, education, etc.
    amount: float = 0.0
    form: str = ""
    source_doc_id: str | None = None


@dataclass
class Calculation:
    id: str
    return_id: str
    line_number: str = ""  # e.g., "1", "2a", "3b"
    description: str = ""
    amount: float = 0.0
    formula: str = ""
    source_refs: list[str] = field(default_factory=list)


@dataclass
class Submission:
    id: str
    return_id: str
    type: SubmissionType = SubmissionType.PAPER
    status: str = "pending"
    submitted_at: str = ""
    irs_ack: str = ""
    confirmation: str = ""


@dataclass
class AuditLog:
    id: str
    return_id: str
    action: str = ""
    actor: str = ""
    timestamp: str = ""
    details: dict = field(default_factory=dict)
    hash: str = ""


@dataclass
class Workpaper:
    id: str
    return_id: str
    doc_id: str | None = None
    checklist_item: str = ""
    status: str = "pending"  # pending, matched, reviewed
    matched_by: str = ""
    reviewed_at: str = ""
    created_at: str = ""


@dataclass
class LeadsheetLine:
    id: str
    return_id: str
    line_number: str = ""
    description: str = ""
    amount: float = 0.0
    source_doc_id: str | None = None
    reviewed: bool = False
    created_at: str = ""


@dataclass
class TaxCalculationResult:
    """Result of a tax calculation."""
    return_id: str
    filing_status: str = ""
    agi: float = 0.0  # Adjusted Gross Income
    taxable_income: float = 0.0
    federal_tax: float = 0.0
    self_employment_tax: float = 0.0
    amt: float = 0.0
    niit: float = 0.0
    additional_medicare: float = 0.0
    total_tax: float = 0.0
    total_credits: float = 0.0
    total_payments: float = 0.0
    refund_or_owed: float = 0.0
    effective_rate: float = 0.0
    marginal_rate: float = 0.0
    calculations: list[dict] = field(default_factory=list)
