"""DuckDB storage for yoraito-tax."""

from __future__ import annotations

from pathlib import Path

import duckdb

from yoraito_core.paths import app_dir


class TaxStore:
    """DuckDB-backed storage for tax data."""

    def __init__(self, db_path: str | None = None):
        if db_path is None:
            db_path = str(app_dir("tax") / "data.duckdb")
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self.conn = duckdb.connect(db_path)
        self._ensure_schema()

    def _ensure_schema(self):
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS taxpayers (
                id VARCHAR PRIMARY KEY, ssn_encrypted VARCHAR NOT NULL,
                first_name VARCHAR NOT NULL, last_name VARCHAR NOT NULL,
                address VARCHAR, city VARCHAR, state VARCHAR(2), zip VARCHAR(10),
                filing_status VARCHAR NOT NULL, created_at TIMESTAMP
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS dependents (
                id VARCHAR PRIMARY KEY, taxpayer_id VARCHAR NOT NULL,
                first_name VARCHAR NOT NULL, last_name VARCHAR NOT NULL,
                ssn_encrypted VARCHAR, relationship VARCHAR,
                date_of_birth VARCHAR, months_lived INTEGER DEFAULT 12,
                is_student BOOLEAN DEFAULT false, is_disabled BOOLEAN DEFAULT false
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS tax_years (
                id VARCHAR PRIMARY KEY, year INTEGER NOT NULL,
                status VARCHAR DEFAULT 'draft', created_at TIMESTAMP
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS tax_returns (
                id VARCHAR PRIMARY KEY, taxpayer_id VARCHAR NOT NULL,
                tax_year_id VARCHAR NOT NULL, filing_status VARCHAR NOT NULL,
                status VARCHAR DEFAULT 'draft', created_at TIMESTAMP,
                submitted_at TIMESTAMP, irs_ack_number VARCHAR,
                pdf_path VARCHAR, evidence_hash VARCHAR
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                id VARCHAR PRIMARY KEY, taxpayer_id VARCHAR NOT NULL,
                tax_year_id VARCHAR NOT NULL, type VARCHAR NOT NULL,
                file_path VARCHAR, extracted_data JSON, uploaded_at TIMESTAMP
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS income_items (
                id VARCHAR PRIMARY KEY, return_id VARCHAR NOT NULL,
                type VARCHAR NOT NULL, source_doc_id VARCHAR,
                amount DOUBLE NOT NULL, description VARCHAR, schedule VARCHAR
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS deductions (
                id VARCHAR PRIMARY KEY, return_id VARCHAR NOT NULL,
                type VARCHAR NOT NULL, amount DOUBLE NOT NULL,
                schedule VARCHAR, source_doc_id VARCHAR
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS credits (
                id VARCHAR PRIMARY KEY, return_id VARCHAR NOT NULL,
                type VARCHAR NOT NULL, amount DOUBLE NOT NULL,
                form VARCHAR, source_doc_id VARCHAR
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS calculations (
                id VARCHAR PRIMARY KEY, return_id VARCHAR NOT NULL,
                line_number VARCHAR NOT NULL, description VARCHAR NOT NULL,
                amount DOUBLE NOT NULL, formula VARCHAR, source_refs JSON
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS submissions (
                id VARCHAR PRIMARY KEY, return_id VARCHAR NOT NULL,
                type VARCHAR NOT NULL, status VARCHAR DEFAULT 'pending',
                submitted_at TIMESTAMP, irs_ack VARCHAR, confirmation VARCHAR
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id VARCHAR PRIMARY KEY, return_id VARCHAR NOT NULL,
                action VARCHAR NOT NULL, actor VARCHAR,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                details JSON, hash VARCHAR NOT NULL
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS bulk_batches (
                id VARCHAR PRIMARY KEY,
                name VARCHAR NOT NULL,
                status VARCHAR DEFAULT 'pending',
                total_returns INTEGER DEFAULT 0,
                completed_returns INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS bulk_batch_items (
                id VARCHAR PRIMARY KEY,
                batch_id VARCHAR NOT NULL,
                return_id VARCHAR NOT NULL,
                taxpayer_name VARCHAR,
                status VARCHAR DEFAULT 'pending',
                error_message VARCHAR
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS workpapers (
                id VARCHAR PRIMARY KEY, return_id VARCHAR NOT NULL,
                doc_id VARCHAR, checklist_item VARCHAR NOT NULL,
                status VARCHAR DEFAULT 'pending', matched_by VARCHAR,
                reviewed_at TIMESTAMP, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS leadsheet (
                id VARCHAR PRIMARY KEY, return_id VARCHAR NOT NULL,
                line_number VARCHAR NOT NULL, description VARCHAR NOT NULL,
                amount DOUBLE NOT NULL, source_doc_id VARCHAR,
                reviewed BOOLEAN DEFAULT false,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # The review step (returns.review_document): existing stores get the column with every document to review
        self.conn.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS review_status VARCHAR DEFAULT 'to_review'")
        # OneDrive / Google Drive / synced folders the firm's documents come from, and what each sync has read
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS drive_sources (
                id VARCHAR PRIMARY KEY, kind VARCHAR NOT NULL, location VARCHAR NOT NULL, name VARCHAR,
                year INTEGER, created_at TIMESTAMP, last_sync TIMESTAMP
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS drive_files (
                source_id VARCHAR NOT NULL, remote_id VARCHAR NOT NULL, name VARCHAR, version VARCHAR,
                status VARCHAR, synced_at TIMESTAMP
            )
        """)
        self.conn.execute("ALTER TABLE drive_files ADD COLUMN IF NOT EXISTS token VARCHAR")   # an unmatched upload
        # Client details from a client list (bulk upload); the spouse's SSN is encrypted like the taxpayer's
        for column in ("spouse_first_name", "spouse_last_name", "spouse_ssn_encrypted", "date_of_birth",
                       "spouse_date_of_birth", "email"):
            self.conn.execute(f"ALTER TABLE taxpayers ADD COLUMN IF NOT EXISTS {column} VARCHAR")
        # Answers to the return's questions (digital assets, foreign accounts, ...), for the IRS forms
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS return_answers (
                return_id VARCHAR NOT NULL, key VARCHAR NOT NULL, value JSON, PRIMARY KEY (return_id, key)
            )
        """)
        self._protect_stored_ssns()

    def _protect_stored_ssns(self):
        """SSNs saved before encryption (clear text in ssn_encrypted) are encrypted in place."""
        from .secure import PREFIX, SSNKeyError, protect_ssn
        for table in ("taxpayers", "dependents"):
            rows = self.conn.execute(f"SELECT id, ssn_encrypted FROM {table} WHERE ssn_encrypted IS NOT NULL "
                                     f"AND ssn_encrypted <> '' AND NOT starts_with(ssn_encrypted, ?)", [PREFIX]).fetchall()
            for row_id, ssn in rows:
                try:
                    self.conn.execute(f"UPDATE {table} SET ssn_encrypted = ? WHERE id = ?", [protect_ssn(ssn), row_id])
                except SSNKeyError:
                    return                      # no key on this machine yet; saving a new SSN will say so

    def get_document(self, doc_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM documents WHERE id = ?", [doc_id]).fetchone()
        if not row:
            return None
        doc = dict(zip([d[0] for d in self.conn.description], row))
        if isinstance(doc.get("extracted_data"), str):
            doc["extracted_data"] = __import__("json").loads(doc["extracted_data"])
        return doc

    def update_document_data(self, doc_id: str, data: dict):
        self.conn.execute("UPDATE documents SET extracted_data = ? WHERE id = ?", [__import__("json").dumps(data), doc_id])

    def set_document_review(self, doc_id: str, status: str):
        self.conn.execute("UPDATE documents SET review_status = ? WHERE id = ?", [status, doc_id])

    def delete_document_entries(self, doc_id: str):
        """The income items and deductions a document gave, before they are rebuilt after review."""
        self.conn.execute("DELETE FROM income_items WHERE source_doc_id = ?", [doc_id])
        self.conn.execute("DELETE FROM deductions WHERE source_doc_id = ?", [doc_id])

    def get_return_documents(self, return_id: str) -> list[dict]:
        """The documents of a return: its taxpayer's, for its year (never other taxpayers')."""
        rows = self.conn.execute(
            "SELECT d.* FROM documents d JOIN tax_returns r ON r.taxpayer_id = d.taxpayer_id "
            "AND r.tax_year_id = d.tax_year_id WHERE r.id = ?", [return_id]).fetchall()
        cols = [d[0] for d in self.conn.description]
        docs = [dict(zip(cols, r)) for r in rows]
        for d in docs:
            if isinstance(d.get("extracted_data"), str):
                try:
                    d["extracted_data"] = __import__("json").loads(d["extracted_data"])
                except ValueError:
                    pass
        return docs

    def get_answers(self, return_id: str) -> dict:
        rows = self.conn.execute("SELECT key, value FROM return_answers WHERE return_id = ?", [return_id]).fetchall()
        return {k: __import__("json").loads(v) for k, v in rows}

    def set_answer(self, return_id: str, key: str, value):
        self.conn.execute("INSERT INTO return_answers (return_id, key, value) VALUES (?, ?, ?) "
                          "ON CONFLICT (return_id, key) DO UPDATE SET value = excluded.value",
                          [return_id, key, __import__("json").dumps(value)])

    def get_dependents(self, taxpayer_id: str) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM dependents WHERE taxpayer_id = ?", [taxpayer_id]).fetchall()
        cols = [d[0] for d in self.conn.description]
        return [dict(zip(cols, r)) for r in rows]

    def save_dependent(self, dep):
        from .secure import protect_ssn                 # never stored in clear text
        self.conn.execute("""
            INSERT INTO dependents (id, taxpayer_id, first_name, last_name, ssn_encrypted, relationship, date_of_birth,
                                    months_lived, is_student, is_disabled)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET first_name = excluded.first_name, last_name = excluded.last_name,
                relationship = excluded.relationship, date_of_birth = excluded.date_of_birth,
                months_lived = excluded.months_lived, is_student = excluded.is_student, is_disabled = excluded.is_disabled
        """, [dep.id, dep.taxpayer_id, dep.first_name, dep.last_name, protect_ssn(dep.ssn_encrypted), dep.relationship,
              dep.date_of_birth, dep.months_lived, dep.is_student, dep.is_disabled])

    def save_taxpayer(self, taxpayer):
        from .secure import protect_ssn                 # never stored in clear text
        self.conn.execute("""
            INSERT INTO taxpayers (id, ssn_encrypted, first_name, last_name, address, city, state, zip, filing_status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                ssn_encrypted=?, first_name=?, last_name=?, address=?, city=?, state=?, zip=?, filing_status=?
        """, [taxpayer.id, protect_ssn(taxpayer.ssn_encrypted), taxpayer.first_name, taxpayer.last_name,
              taxpayer.address, taxpayer.city, taxpayer.state, taxpayer.zip_code, taxpayer.filing_status.value if hasattr(taxpayer.filing_status, 'value') else taxpayer.filing_status, taxpayer.created_at or None,
              protect_ssn(taxpayer.ssn_encrypted), taxpayer.first_name, taxpayer.last_name, taxpayer.address,
              taxpayer.city, taxpayer.state, taxpayer.zip_code, taxpayer.filing_status.value if hasattr(taxpayer.filing_status, 'value') else taxpayer.filing_status])

    def set_taxpayer_details(self, taxpayer_id: str, details: dict):
        """Spouse, dates of birth and email from a client list; blank values leave what is stored."""
        from .secure import protect_ssn
        columns = {"spouse_first_name": "spouse_first_name", "spouse_last_name": "spouse_last_name",
                   "spouse_ssn": "spouse_ssn_encrypted", "date_of_birth": "date_of_birth",
                   "spouse_date_of_birth": "spouse_date_of_birth", "email": "email"}
        for key, column in columns.items():
            value = details.get(key)
            if value:
                self.conn.execute(f"UPDATE taxpayers SET {column} = ? WHERE id = ?",
                                  [protect_ssn(value) if key == "spouse_ssn" else value, taxpayer_id])

    def fill_taxpayer_blanks(self, taxpayer_id: str, values: dict) -> bool:
        """Fill the taxpayer's empty SSN, address, city, state or ZIP; never overwrite. True if anything was filled."""
        from .secure import protect_ssn
        columns = {"ssn": "ssn_encrypted", "address": "address", "city": "city", "state": "state", "zip": "zip"}
        filled = False
        for key, column in columns.items():
            value = values.get(key)
            if not value:
                continue
            current = self.conn.execute(f"SELECT {column} FROM taxpayers WHERE id = ?", [taxpayer_id]).fetchone()
            if current and not current[0]:
                self.conn.execute(f"UPDATE taxpayers SET {column} = ? WHERE id = ?",
                                  [protect_ssn(value) if key == "ssn" else value, taxpayer_id])
                filled = True
        return filled

    def get_taxpayer_details(self, taxpayer_id: str) -> dict:
        row = self.conn.execute("SELECT spouse_first_name, spouse_last_name, spouse_ssn_encrypted, date_of_birth, "
                                "spouse_date_of_birth, email FROM taxpayers WHERE id = ?", [taxpayer_id]).fetchone()
        keys = ("spouse_first_name", "spouse_last_name", "spouse_ssn_encrypted", "date_of_birth",
                "spouse_date_of_birth", "email")
        return dict(zip(keys, row)) if row else {}

    def save_return(self, tax_return):
        self.conn.execute("""
            INSERT INTO tax_returns (id, taxpayer_id, tax_year_id, filing_status, status, created_at, submitted_at, irs_ack_number, pdf_path, evidence_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                taxpayer_id=?, tax_year_id=?, filing_status=?, status=?, submitted_at=?, irs_ack_number=?, pdf_path=?, evidence_hash=?
        """, [tax_return.id, tax_return.taxpayer_id, tax_return.tax_year_id,
              tax_return.filing_status.value if hasattr(tax_return.filing_status, 'value') else tax_return.filing_status,
              tax_return.status.value if hasattr(tax_return.status, 'value') else tax_return.status,
              tax_return.created_at or None, tax_return.submitted_at or None, tax_return.irs_ack_number,
              tax_return.pdf_path, tax_return.evidence_hash,
              tax_return.taxpayer_id, tax_return.tax_year_id,
              tax_return.filing_status.value if hasattr(tax_return.filing_status, 'value') else tax_return.filing_status,
              tax_return.status.value if hasattr(tax_return.status, 'value') else tax_return.status,
              tax_return.submitted_at or None, tax_return.irs_ack_number, tax_return.pdf_path, tax_return.evidence_hash])

    def save_income_item(self, item):
        self.conn.execute("""
            INSERT INTO income_items (id, return_id, type, source_doc_id, amount, description, schedule)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                return_id=?, type=?, source_doc_id=?, amount=?, description=?, schedule=?
        """, [item.id, item.return_id, item.type, item.source_doc_id, item.amount, item.description, item.schedule,
              item.return_id, item.type, item.source_doc_id, item.amount, item.description, item.schedule])

    def save_deduction(self, deduction):
        self.conn.execute("""
            INSERT INTO deductions (id, return_id, type, amount, schedule, source_doc_id)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                return_id=?, type=?, amount=?, schedule=?, source_doc_id=?
        """, [deduction.id, deduction.return_id, deduction.type, deduction.amount, deduction.schedule, deduction.source_doc_id,
              deduction.return_id, deduction.type, deduction.amount, deduction.schedule, deduction.source_doc_id])

    def save_credit(self, credit):
        self.conn.execute("""
            INSERT INTO credits (id, return_id, type, amount, form, source_doc_id)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                return_id=?, type=?, amount=?, form=?, source_doc_id=?
        """, [credit.id, credit.return_id, credit.type, credit.amount, credit.form, credit.source_doc_id,
              credit.return_id, credit.type, credit.amount, credit.form, credit.source_doc_id])

    def save_calculation(self, calc):
        self.conn.execute("""
            INSERT INTO calculations (id, return_id, line_number, description, amount, formula, source_refs)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                return_id=?, line_number=?, description=?, amount=?, formula=?, source_refs=?
        """, [calc.id, calc.return_id, calc.line_number, calc.description, calc.amount, calc.formula,
              __import__("json").dumps(calc.source_refs),
              calc.return_id, calc.line_number, calc.description, calc.amount, calc.formula,
              __import__("json").dumps(calc.source_refs)])

    def save_document(self, doc):
        self.conn.execute("""
            INSERT INTO documents (id, taxpayer_id, tax_year_id, type, file_path, extracted_data, uploaded_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                taxpayer_id=?, tax_year_id=?, type=?, file_path=?, extracted_data=?, uploaded_at=?
        """, [doc.id, doc.taxpayer_id, doc.tax_year_id, doc.type.value if hasattr(doc.type, 'value') else doc.type,
              doc.file_path, __import__("json").dumps(doc.extracted_data), doc.uploaded_at or None,
              doc.taxpayer_id, doc.tax_year_id, doc.type.value if hasattr(doc.type, 'value') else doc.type,
              doc.file_path, __import__("json").dumps(doc.extracted_data), doc.uploaded_at or None])

    def get_taxpayers(self):
        rows = self.conn.execute("SELECT * FROM taxpayers").fetchall()
        cols = [d[0] for d in self.conn.description]
        return [dict(zip(cols, r)) for r in rows]

    def get_returns(self, taxpayer_id: str = None):
        if taxpayer_id:
            rows = self.conn.execute("SELECT * FROM tax_returns WHERE taxpayer_id = ?", [taxpayer_id]).fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM tax_returns").fetchall()
        cols = [d[0] for d in self.conn.description]
        return [dict(zip(cols, r)) for r in rows]

    def get_income_items(self, return_id: str):
        rows = self.conn.execute("SELECT * FROM income_items WHERE return_id = ?", [return_id]).fetchall()
        cols = [d[0] for d in self.conn.description]
        return [dict(zip(cols, r)) for r in rows]

    def get_deductions(self, return_id: str):
        rows = self.conn.execute("SELECT * FROM deductions WHERE return_id = ?", [return_id]).fetchall()
        cols = [d[0] for d in self.conn.description]
        return [dict(zip(cols, r)) for r in rows]

    def get_credits(self, return_id: str):
        rows = self.conn.execute("SELECT * FROM credits WHERE return_id = ?", [return_id]).fetchall()
        cols = [d[0] for d in self.conn.description]
        return [dict(zip(cols, r)) for r in rows]

    def get_calculations(self, return_id: str):
        rows = self.conn.execute("SELECT * FROM calculations WHERE return_id = ?", [return_id]).fetchall()
        cols = [d[0] for d in self.conn.description]
        return [dict(zip(cols, r)) for r in rows]

    def save_bulk_batch(self, batch_id: str, name: str, total: int):
        self.conn.execute("""
            INSERT INTO bulk_batches (id, name, total_returns, status)
            VALUES (?, ?, ?, 'pending')
            ON CONFLICT (id) DO UPDATE SET name = ?, total_returns = ?
        """, [batch_id, name, total, name, total])

    def add_bulk_item(self, item_id: str, batch_id: str, return_id: str, taxpayer_name: str):
        self.conn.execute("""
            INSERT INTO bulk_batch_items (id, batch_id, return_id, taxpayer_name, status)
            VALUES (?, ?, ?, ?, 'pending')
        """, [item_id, batch_id, return_id, taxpayer_name])

    def update_bulk_item(self, item_id: str, status: str, error: str = ""):
        self.conn.execute("""
            UPDATE bulk_batch_items SET status = ?, error_message = ? WHERE id = ?
        """, [status, error, item_id])

    def get_bulk_batches(self):
        rows = self.conn.execute("SELECT * FROM bulk_batches ORDER BY created_at DESC").fetchall()
        cols = [d[0] for d in self.conn.description]
        return [dict(zip(cols, r)) for r in rows]

    def get_bulk_items(self, batch_id: str):
        rows = self.conn.execute("SELECT * FROM bulk_batch_items WHERE batch_id = ?", [batch_id]).fetchall()
        cols = [d[0] for d in self.conn.description]
        return [dict(zip(cols, r)) for r in rows]

    def return_year(self, return_id: str) -> int | None:
        """The tax year of a return (from its tax_years row), or None when the return or its year is not found."""
        row = self.conn.execute("SELECT y.year FROM tax_returns r JOIN tax_years y ON y.id = r.tax_year_id WHERE r.id = ?",
                                [return_id]).fetchone()
        return int(row[0]) if row and row[0] is not None else None

    def close(self):
        self.conn.close()

    def query(self, sql: str):
        rows = self.conn.execute(sql).fetchall()
        cols = [d[0] for d in self.conn.description]
        return [dict(zip(cols, r)) for r in rows]
