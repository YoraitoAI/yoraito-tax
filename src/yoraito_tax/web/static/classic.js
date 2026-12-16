  let currentTaxpayerId = null;
  let currentReturnId = null;

  async function createTaxpayer() {
    const firstName = document.getElementById('first-name').value;
    const lastName = document.getElementById('last-name').value;
    const filingStatus = document.getElementById('filing-status').value;
    const state = document.getElementById('state').value;
    if (!firstName || !lastName) { alert('Enter first and last name'); return; }

    const fd = new FormData();
    fd.append('first_name', firstName);
    fd.append('last_name', lastName);
    fd.append('filing_status', filingStatus);
    fd.append('state', state);

    const res = await fetch('/api/taxpayer', { method: 'POST', body: fd });
    const data = await res.json();
    currentTaxpayerId = data.id;
    document.getElementById('taxpayer-result').innerHTML = `<div class="status success">Created: ${data.name} (ID: ${data.id})</div>`;
    document.getElementById('taxpayer-id').value = data.id;
  }

  async function createReturn() {
    const taxpayerId = document.getElementById('taxpayer-id').value;
    const year = document.getElementById('tax-year').value;
    if (!taxpayerId) { alert('Enter taxpayer ID'); return; }

    const fd = new FormData();
    fd.append('taxpayer_id', taxpayerId);
    fd.append('year', year);
    fd.append('filing_status', document.getElementById('filing-status').value);

    const res = await fetch('/api/return', { method: 'POST', body: fd });
    if (!res.ok) {
      const err = await res.json();
      document.getElementById('return-result').innerHTML = `<div class="status error">Error: ${err.detail}</div>`;
      return;
    }
    const data = await res.json();
    currentReturnId = data.id;
    document.getElementById('return-result').innerHTML = `<div class="status success">Return created: ${data.id}</div>`;
    document.getElementById('calc-return-id').value = data.id;
    document.getElementById('export-return-id').value = data.id;
  }

  async function uploadDoc() {
    const file = document.getElementById('doc-file').files[0];
    if (!file) return;
    const taxpayerId = document.getElementById('taxpayer-id').value;
    const year = document.getElementById('tax-year').value;
    if (!taxpayerId) { alert('Create taxpayer first'); return; }

    const fd = new FormData();
    fd.append('file', file);
    fd.append('taxpayer_id', taxpayerId);
    fd.append('year', year);

    document.getElementById('loading').style.display = 'block';
    try {
      const res = await fetch('/api/ingest', { method: 'POST', body: fd });
      const data = await res.json();
      document.getElementById('doc-result').innerHTML = `<div class="status success">Ingested: ${data.type} (ID: ${data.doc_id})</div>`;
      const list = document.getElementById('doc-list');
      list.innerHTML += `<div class="doc-item"><span>${file.name}</span><span>${data.type}</span></div>`;
    } catch (e) {
      document.getElementById('doc-result').innerHTML = `<div class="status error">Error: ${e.message}</div>`;
    } finally {
      document.getElementById('loading').style.display = 'none';
    }
  }

  async function calculate() {
    const returnId = document.getElementById('calc-return-id').value;
    const state = document.getElementById('calc-state').value;
    if (!returnId) { alert('Enter return ID'); return; }

    document.getElementById('loading').style.display = 'block';
    const fd = new FormData();
    fd.append('return_id', returnId);
    fd.append('state', state);

    try {
      const res = await fetch('/api/calculate', { method: 'POST', body: fd });
      if (!res.ok) throw new Error((await res.json()).detail);
      const data = await res.json();
      let html = '<div class="result"><h4>Tax Calculation Results</h4>';
      html += `<div class="result-line"><span>Filing Status</span><span>${data.filing_status}</span></div>`;
      html += `<div class="result-line"><span>Total Income</span><span>$${data.total_income.toLocaleString()}</span></div>`;
      html += `<div class="result-line"><span>AGI</span><span>$${data.agi.toLocaleString()}</span></div>`;
      html += `<div class="result-line"><span>Taxable Income</span><span>$${data.taxable_income.toLocaleString()}</span></div>`;
      html += `<div class="result-line"><span>Federal Tax</span><span>$${data.federal_tax.toLocaleString()}</span></div>`;
      if (data.self_employment_tax > 0) html += `<div class="result-line"><span>SE Tax</span><span>$${data.self_employment_tax.toLocaleString()}</span></div>`;
      if (data.state_tax > 0) html += `<div class="result-line"><span>State Tax</span><span>$${data.state_tax.toLocaleString()}</span></div>`;
      html += `<div class="result-line"><span>Total Tax</span><span>$${data.total_tax.toLocaleString()}</span></div>`;
      html += `<div class="result-line"><span>Total Credits</span><span>$${data.total_credits.toLocaleString()}</span></div>`;
      html += `<div class="result-line"><span>Total Payments</span><span>$${data.total_payments.toLocaleString()}</span></div>`;
      const refundOrOwed = data.refund_or_owed >= 0 ? 'Refund' : 'Amount Owed';
      html += `<div class="result-line"><span>${refundOrOwed}</span><span>$${Math.abs(data.refund_or_owed).toLocaleString()}</span></div>`;
      html += `<div class="result-line"><span>Effective Rate</span><span>${data.effective_rate}%</span></div>`;
      html += `<div class="result-line"><span>Marginal Rate</span><span>${(data.marginal_rate * 100).toFixed(0)}%</span></div>`;
      html += '</div>';
      document.getElementById('calc-result').innerHTML = html;
    } catch (e) {
      document.getElementById('calc-result').innerHTML = `<div class="status error">Error: ${e.message}</div>`;
    } finally {
      document.getElementById('loading').style.display = 'none';
    }
  }

  async function suggestDeductions() {
    const returnId = document.getElementById('calc-return-id').value;
    if (!returnId) { alert('Enter return ID'); return; }
    const fd = new FormData();
    fd.append('return_id', returnId);
    const res = await fetch('/api/suggest-deductions', { method: 'POST', body: fd });
    const data = await res.json();
    if (data.suggestions && data.suggestions.length > 0) {
      let html = '<div class="status info">AI Suggestions:</div>';
      data.suggestions.forEach(s => { html += `<div class="doc-item"><span>${s.description || s.type}</span><span>$${s.estimated_amount || 0}</span></div>`; });
      document.getElementById('calc-result').innerHTML += html;
    } else {
      document.getElementById('calc-result').innerHTML += '<div class="status info">No AI suggestions available (open AI settings in the main app)</div>';
    }
  }

  async function checkCompliance() {
    const returnId = document.getElementById('calc-return-id').value;
    if (!returnId) { alert('Enter return ID'); return; }
    const fd = new FormData();
    fd.append('return_id', returnId);
    const res = await fetch('/api/check-compliance', { method: 'POST', body: fd });
    const data = await res.json();
    if (data.issues && data.issues.length > 0) {
      let html = '<div class="status error">Compliance Issues:</div>';
      data.issues.forEach(i => { html += `<div class="doc-item"><span>${i}</span></div>`; });
      document.getElementById('calc-result').innerHTML += html;
    } else {
      document.getElementById('calc-result').innerHTML += '<div class="status success">No compliance issues found</div>';
    }
  }

  async function exportPDF() {
    const returnId = document.getElementById('export-return-id').value;
    if (!returnId) { alert('Enter return ID'); return; }
    const fd = new FormData();
    fd.append('return_id', returnId);
    const res = await fetch('/api/export-pdf', { method: 'POST', body: fd });
    if (res.ok) {
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = 'tax_return.pdf'; a.click();
      URL.revokeObjectURL(url);
      document.getElementById('export-result').innerHTML = '<div class="status success">PDF downloaded</div>';
    } else {
      document.getElementById('export-result').innerHTML = '<div class="status error">Export failed</div>';
    }
  }

  async function exportEvidence() {
    const returnId = document.getElementById('export-return-id').value;
    if (!returnId) { alert('Enter return ID'); return; }
    const fd = new FormData();
    fd.append('return_id', returnId);
    const res = await fetch('/api/export-evidence', { method: 'POST', body: fd });
    if (res.ok) {
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = 'evidence.zip'; a.click();
      URL.revokeObjectURL(url);
      document.getElementById('export-result').innerHTML = '<div class="status success">Evidence pack downloaded</div>';
    } else {
      document.getElementById('export-result').innerHTML = '<div class="status error">Export failed</div>';
    }
  }

  async function generateReport() {
    const returnId = document.getElementById('export-return-id').value;
    if (!returnId) { alert('Enter return ID'); return; }
    const fd = new FormData();
    fd.append('return_id', returnId);
    const res = await fetch('/api/report', { method: 'POST', body: fd });
    const data = await res.json();
    document.getElementById('export-result').innerHTML = `<div class="status info"><pre>${data.report}</pre></div>`;
  }

  // The desktop shell's CSP (script-src 'self') blocks inline on...= attributes, so the buttons are wired here.
  function pickDoc() { document.getElementById('doc-file').click(); }
  document.querySelectorAll('[data-action]').forEach(el => el.addEventListener('click', () => window[el.dataset.action]()));
  document.querySelectorAll('[data-change]').forEach(el => el.addEventListener('change', () => window[el.dataset.change]()));
