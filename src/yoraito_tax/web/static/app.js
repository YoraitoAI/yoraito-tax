const money = v => v == null ? "" : (v < 0 ? "-" : "") + "$" + Math.abs(Math.round(v)).toLocaleString("en-US");
// numbers with thousands commas; a name or an EIN as it is (Number("Target Corporation") is NaN)
const plain = v => v == null ? "" : typeof v === "number" || /^-?\d+(\.\d+)?$/.test(String(v)) ? Number(v).toLocaleString("en-US") : String(v);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const $ = id => document.getElementById(id);
// A document type as the form is named: w2 -> W-2, k1 -> K-1, 1099_int -> 1099-INT, ssa_1099 -> SSA-1099
const kind = t => ({w2: "W-2", k1: "K-1"})[t] || String(t || "").toUpperCase().replace("_", "-");
let current = null, tab = "documents", openDoc = null, openLine = null;
let SEASON = 2026;   // the newest year the app can file in full; replaced from /api/health at start

function toast(text) { const t = $("toast"); t.textContent = text; t.style.display = "block"; setTimeout(() => t.style.display = "none", 2600); }
async function api(path, options) {
  const res = await fetch(path, options);
  if (!res.ok) { let detail = res.statusText; try { detail = (await res.json()).detail || detail; } catch (e) {} throw new Error(detail); }
  return res;
}

async function loadReturns(select) {
  const list = await (await api("/api/returns")).json();
  $("returns").innerHTML = list.map(r => `<button class="ret ${current && current.id === r.id ? "on" : ""}" data-id="${r.id}">
      <b>${esc(r.name)}</b><span>${r.year} · ${esc(r.filing_status.replaceAll("_", " "))}</span>
      ${r.to_review ? `<span class="chip warn">${r.to_review} to review</span>` : ""}
      ${r.refund_or_owed != null ? `<span class="chip ${r.refund_or_owed >= 0 ? "ok" : "warn"}">${r.refund_or_owed >= 0 ? "refund " : "owes "}${money(Math.abs(r.refund_or_owed))}</span>` : ""}
    </button>`).join("") || `<div class="sub">No returns yet.</div>`;
  document.querySelectorAll(".ret").forEach(b => b.onclick = () => openReturn(b.dataset.id));
  if (select) openReturn(select);
}

async function openReturn(id) {
  current = await (await api(`/api/returns/${id}`)).json();
  document.querySelectorAll(".ret").forEach(b => b.classList.toggle("on", b.dataset.id === id));
  render();
}

function render() {
  const r = current, t = r.totals;
  const owed = t.refund_or_owed < 0;
  // The cards show the form's whole-dollar lines, so they always match the Form 1040 tab and the PDF
  const line = (k, fallback) => r.form_1040[k] ? r.form_1040[k].amount : fallback;
  $("main").innerHTML = `
    <div class="head"><div><h2>${esc(r.name)}</h2><div class="meta">${r.tax_year} · ${esc(r.filing_status.replaceAll("_", " "))} · ${r.deduction} deduction</div></div><button class="btn ghost" id="client-details">Client details</button></div>
    <div class="figures">
      <div class="fig big"><small>${owed ? "Amount owed (line 37)" : "Refund (line 34)"}</small><b>${money(line(owed ? "37" : "34", Math.abs(t.refund_or_owed)))}</b></div>
      <div class="fig"><small>Total tax (line 24)</small><b>${money(line("24", t.total_tax))}</b></div>
      <div class="fig"><small>Payments (line 33)</small><b>${money(line("33", t.total_payments))}</b></div>
      <div class="fig"><small>Adjusted gross income (line 11a)</small><b>${money(line("11a", t.agi))}</b></div>
      ${r.state ? `<div class="fig" title="${esc(r.state.notes)}"><small>${esc(r.state.name)} tax <span class="chip ${r.state.status === "verified" ? "ok" : "warn"}" title="${r.state.status === "verified" ? "This state's rates and deductions were checked against its own instructions for the year. The amount is still worked out from what is in this return." : "This state's rates are not yet checked against its instructions for the year."}">${r.state.status === "verified" ? "rates checked" : "rates estimated"}</span></small><b>${money(r.state.tax)}</b></div>` : ""}
    </div>
    <div class="tabs">${[["documents", `Documents (${r.documents.length})`], ["form", "Form 1040"],
      ["tasks", `Tasks (${r.checks.length + r.questions.filter(q => q.answer == null).length})`], ["ask", "Ask Yoraito AI"], ["export", "Export"]]
      .map(([k, label]) => `<button class="tab ${tab === k ? "on" : ""}" data-tab="${k}">${label}</button>`).join("")}</div>
    <div class="panel" id="panel"></div>`;
  document.querySelectorAll(".tab").forEach(b => b.onclick = () => { tab = b.dataset.tab; render(); });
  $("client-details").onclick = () => openClientDetails().catch(e => toast(e.message));
  ({documents, form: formTab, tasks, ask, export: exportTab})[tab]();
}

function documents() {
  const r = current;
  $("panel").innerHTML = `
    <div class="row-end" style="justify-content:flex-start;margin:0 0 10px"><label class="btn small ghost" for="prior-file">Last year's return (PDF): fill in the client and list what to expect</label><input type="file" id="prior-file" accept=".pdf" hidden></div>
    <div class="drop" id="drop">Drop W-2, 1099, 1098, SSA-1099 or K-1 PDFs here, or <label style="color:var(--accent);cursor:pointer"><u>choose files</u><input type="file" id="files" accept=".pdf,.csv" multiple hidden></label>.
      Values are read from the IRS box labels; a model only proposes, and nothing it proposes counts until you accept it.</div>
    <table><thead><tr><th>Document</th><th>File</th><th>Type</th><th>Review</th><th></th></tr></thead><tbody>
    ${r.documents.map(d => `<tr><td>${esc(d.doc_id)}</td><td>${esc(d.file || "")}</td><td>${esc(kind(d.type))}</td>
       <td>${d.review === "reviewed" ? '<span class="chip ok">reviewed</span>' : '<span class="chip warn">to review</span>'}</td>
       <td class="num"><button class="btn small ghost" data-doc="${d.doc_id}">Review</button></td></tr>`).join("")
       || `<tr><td colspan="5" class="src">No documents yet.</td></tr>`}</tbody></table>
    <div id="review"></div>`;
  const drop = $("drop");
  drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = e => { e.preventDefault(); drop.classList.remove("over"); upload(e.dataTransfer.files); };
  $("files").onchange = e => upload(e.target.files);
  $("prior-file").onchange = async e => {
    const fd = new FormData(); fd.append("file", e.target.files[0]);
    try {
      const done = await (await api(`/api/returns/${current.id}/prior-year`, {method: "POST", body: fd})).json();
      toast(`${done.file}: ${done.expected} document(s) expected, ${done.missing} not yet received`);
      tab = "tasks"; await loadReturns(current.id);
    } catch (err) { toast(err.message); }
  };
  document.querySelectorAll("[data-doc]").forEach(b => b.onclick = () => showReview(b.dataset.doc));
  if (openDoc) showReview(openDoc);
}

async function upload(files) {
  for (const file of files) {
    const fd = new FormData();
    fd.append("file", file); fd.append("taxpayer_id", current.taxpayer_id); fd.append("year", current.tax_year);
    try { const done = await (await api("/api/ingest", {method: "POST", body: fd})).json(); openDoc = done.doc_id;
      toast((done.warnings || []).length ? `${file.name}: ${done.warnings[done.warnings.length - 1]}` : `${file.name}: read, to review`); }
    catch (e) { toast(`${file.name}: ${e.message}`); }
  }
  await loadReturns(current.id);
}

const PROPOSAL_METHOD = {ocr: "read by OCR: check it", model: "model", table: "table", form_field_name: "form field"};

async function showReview(docId) {
  openDoc = docId;
  const d = await (await api(`/api/documents/${docId}`)).json();
  const proposed = Object.entries(d.proposed), accepted = new Set(d.accepted || []), labels = Object.fromEntries(d.boxes || []);
  // The boxes read from the document, then any a person entered that the reader did not find
  const values = [...Object.entries(d.values),
    ...Object.keys(d.corrections).filter(f => !(f in d.values) && !(f in d.proposed)).map(f => [f, {value: "", quote: "entered by you", page: "—"}])];
  const row = (f, value, quote, page) => `<tr><td>${esc(labels[f] || f.replaceAll("_", " "))}</td>
      <td class="num"><input type="text" data-field="${esc(f)}" value="${esc(value)}" aria-label="${esc(labels[f] || f)}"></td>
      <td class="quote">${esc(quote)}</td><td>${esc(page)}</td></tr>`;
  const missing = () => (d.boxes || []).filter(([f]) => !(f in d.proposed) && !document.querySelector(`[data-field="${CSS.escape(f)}"]`));
  // a proposal counts once it was accepted as read or typed over (a correction); show it that way when reopened
  const counted = f => accepted.has(f) || f in d.corrections;
  const shown = f => String(plain(d.corrections[f] ? d.corrections[f].value : d.proposed[f].value));
  $("review").innerHTML = `<div class="review"><h4>Review ${esc(kind(d.type))} ${esc(docId)}${d.file ? ` · ${esc(d.file)}` : ""}</h4>
    ${(d.warnings || []).map(w => `<p class="note" role="alert">${esc(w)}</p>`).join("")}
    <table><thead><tr><th>Field</th><th class="num">Value</th><th>Found as</th><th>Page</th></tr></thead><tbody id="review-rows">
    ${values.map(([f, v]) => row(f, d.corrections[f] ? d.corrections[f].value : v.value, v.quote, v.page)).join("")
      || `<tr id="no-values"><td colspan="4" class="src">${proposed.length
        ? "No box values were read from the PDF's text: see the proposed values below." : "No box values were found."}</td></tr>`}
    </tbody></table>
    ${(d.boxes || []).length ? `<div class="row-end" style="justify-content:flex-start;gap:8px;margin-top:10px">
      <label for="add-box" class="src">Add a box the reader missed</label><select id="add-box"></select>
      <input type="text" id="add-value" aria-label="Amount for the box" placeholder="Amount as printed">
      <button class="btn small ghost" id="add-box-btn" type="button">Add</button></div>` : ""}
    ${proposed.length ? `<h4 style="margin-top:14px">Proposed (not counted until you accept)</h4>
      <p class="src">Tick a value to accept it as read, or type the right one (what you type counts). Untick one to stop counting it.</p><table><tbody>
      ${proposed.map(([f, p]) => { const done = counted(f); return `<tr><td><label><input type="checkbox" data-accept="${esc(f)}"${done ? " checked" : ""}> ${esc(f.replaceAll("_", " "))}</label></td>
        <td class="num"><input type="text" data-proposal="${esc(f)}" value="${esc(shown(f))}" aria-label="${esc(f)} (proposed)"></td>
        <td class="quote">${esc(p.quote)}</td><td class="src">${esc(PROPOSAL_METHOD[p.method] || p.method)}${done ? (d.corrections[f] ? " · corrected, counted" : " · accepted, counted") : ""}</td></tr>`; }).join("")}</tbody></table>` : ""}
    <div class="row-end"><button class="btn" id="save-review">Mark reviewed</button></div></div>`;
  const fillMissing = () => { if ($("add-box")) $("add-box").innerHTML = missing().map(([f, label]) =>
    `<option value="${esc(f)}">${esc(label)}</option>`).join(""); };
  fillMissing();
  if ($("add-box-btn")) $("add-box-btn").onclick = () => {
    const f = $("add-box").value, value = $("add-value").value.trim();
    if (!f || !value) { toast("Choose a box and type its amount"); return; }
    if ($("no-values")) $("no-values").remove();
    $("review-rows").insertAdjacentHTML("beforeend", row(f, value, "entered by you", "—"));
    $("add-value").value = ""; fillMissing();
  };
  $("save-review").onclick = async () => {
    const corrections = {};
    document.querySelectorAll("[data-field]").forEach(i => {
      const was = d.values[i.dataset.field] || d.corrections[i.dataset.field];
      const original = was ? was.value : "", raw = i.value.replace(/[$,]/g, "");
      const value = isNaN(Number(raw)) || raw === "" ? i.value : Number(raw);
      if (String(value) !== String(original)) corrections[i.dataset.field] = value;
    });
    // a proposal typed over is the person's value (a correction, which counts); one ticked as read is accepted
    document.querySelectorAll("[data-proposal]").forEach(i => {
      const raw = i.value.replace(/[$,]/g, "").trim(), was = shown(i.dataset.proposal);
      if (i.value.trim() !== was && raw !== "") corrections[i.dataset.proposal] = isNaN(Number(raw)) ? i.value.trim() : Number(raw);
    });
    const accept = [...document.querySelectorAll("[data-accept]:checked")].map(c => c.dataset.accept).filter(f => !(f in corrections));
    const unaccept = [...document.querySelectorAll("[data-accept]:not(:checked)")].map(c => c.dataset.accept)
      .filter(f => counted(f) && !(f in corrections));
    await api(`/api/documents/${docId}/review`, {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({accept, corrections, unaccept})});
    openDoc = null; toast("Reviewed"); await loadReturns(current.id);
  };
}

function formTab() {
  // In form order: 1a, 1z, 2b, 9, 11a ... (a JavaScript object lists keys like "9" before "1a")
  const order = k => { const m = /^(\d+)(.*)$/.exec(k) || [0, 999, k]; return [Number(m[1]), m[2]]; };
  const lines = Object.entries(current.form_1040).sort((a, b) => {
    const [x, y] = [order(a[0]), order(b[0])]; return x[0] - y[0] || x[1].localeCompare(y[1]); });
  // "(3f2a91c0)" in a line's source reads as the document's file name
  const files = Object.fromEntries(current.documents.filter(d => d.file).map(d => [d.doc_id, d.file]));
  const named = s => esc(s).replace(/\(([0-9a-f]{8})\)/g, (m, id) => files[id] ? `(${esc(files[id])})` : m);
  $("panel").innerHTML = `<div class="src" style="margin-bottom:8px">Click a line to see where it came from. Schedules attached: ${current.schedules.map(s => esc(s.replace("_", " "))).join(", ") || "none"}.</div>
    <table><thead><tr><th>Line</th><th class="num">Amount</th><th>From</th></tr></thead><tbody>
    ${lines.map(([line, e]) => `<tr class="click" data-line="${esc(line)}"><td>${esc(line)}</td><td class="num">${plain(e.amount)}</td>
      <td class="src">${openLine === line ? e.from.map(named).join("<br>") : named(e.from[0] || "") + (e.from.length > 1 ? ` (+${e.from.length - 1})` : "")}</td></tr>`).join("")}
    </tbody></table>`;
  document.querySelectorAll("[data-line]").forEach(tr => tr.onclick = () => { openLine = openLine === tr.dataset.line ? null : tr.dataset.line; formTab(); });
}

function tasks() {
  const r = current;
  $("panel").innerHTML = `
    ${r.questions.map(q => `<div class="q"><div class="row"><div>${esc(q.text)} <span class="src">(${esc(q.form.replace("_", " "))})</span></div>
      <div class="seg"><button data-q="${q.key}" data-v="true" class="${q.answer === true ? "on" : ""}">Yes</button><button data-q="${q.key}" data-v="false" class="${q.answer === false ? "on" : ""}">No</button></div></div></div>`).join("")}
    ${r.expected_documents ? `<h4 style="margin:14px 0 4px">Expected from the ${r.expected_documents.from_year} return</h4>
      <table><thead><tr><th>Document</th><th>Why</th><th>Status</th></tr></thead><tbody>
      ${r.expected_documents.items.map(i => `<tr><td>${esc(i.what)}</td><td class="src">${esc(i.why)}</td>
        <td>${i.status === "received" ? `<span class="chip ok">received</span> <span class="src">${i.received.map(x => esc(x.file || x.doc_id)).join(", ")}</span>`
          : i.status === "expected" ? '<span class="chip warn">not yet received</span>' : '<span class="src">ask the client</span>'}</td></tr>`).join("")}
      ${r.expected_documents.unexpected.map(u => `<tr><td>${esc(u.file || u.doc_id)}</td><td class="src">new this year (${esc(kind(u.type))})</td><td><span class="chip ok">received</span></td></tr>`).join("")}
      </tbody></table>` : `<p class="src" style="margin-top:12px">Upload last year's return on the Documents tab to see which documents to expect.</p>`}
    <h4 style="margin:14px 0 4px">Checks</h4>
    ${r.checks.map(c => `<div class="task"><span>•</span><span>${esc(c)}</span></div>`).join("") || `<div class="src">Nothing to check.</div>`}`;
  document.querySelectorAll("[data-q]").forEach(b => b.onclick = async () => {
    await api(`/api/returns/${r.id}/answers`, {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({[b.dataset.q]: b.dataset.v === "true"})});
    await openReturn(r.id);
  });
}

function ask() {
  $("panel").innerHTML = `<label for="question" class="src">Ask about this return. Yoraito AI answers from the return's figures and names any number it could not check.</label>
    <textarea id="question" placeholder="Why is the refund lower than last year?"></textarea>
    <div class="row-end"><button class="btn" id="ask-btn">Ask</button></div><div id="answer"></div>`;
  $("ask-btn").onclick = async () => {
    const fd = new FormData(); fd.append("return_id", current.id); fd.append("question", $("question").value);
    $("answer").innerHTML = `<div class="answer">Asking…</div>`;
    const a = await (await api("/api/ask", {method: "POST", body: fd})).json();
    const text = esc(a.answer || a.error).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");   // the model's **bold**
    $("answer").innerHTML = `<div class="answer">${text}</div>` +
      (a.unchecked_numbers.length ? `<div class="note">Not found in the return's figures: ${a.unchecked_numbers.map(esc).join(", ")}</div>` : "");
  };
}

function exportTab() {
  $("panel").innerHTML = `<p class="src">The IRS forms are the official ${current.tax_year} PDFs, filled from this return. The evidence pack holds the documents, the filled forms and a hash-chained record of every line and its source, with a verifier.</p>
    <div class="row-end" style="justify-content:flex-start"><button class="btn" id="pdf">IRS forms (PDF)</button><button class="btn ghost" id="pack">Evidence pack (ZIP)</button></div>
    <h4 style="margin:18px 0 4px">For your tax software</h4>
    <p class="src">Lacerte, ProConnect Tax, UltraTax CS, CCH Axcess Tax and Drake Tax take source documents as PDFs and sales as a spreadsheet; the input sheet lists every box with the screen it goes on in each.</p>
    <div class="row-end" style="justify-content:flex-start;flex-wrap:wrap;gap:8px">
      <a class="btn ghost" href="/api/returns/${current.id}/software/input-sheet">Input sheet (Excel)</a>
      <a class="btn ghost" href="/api/returns/${current.id}/software/source-documents">Source documents (PDF)</a>
      ${current.documents.some(d => d.type === "1099_b") ? `<a class="btn ghost" href="/api/returns/${current.id}/software/sales">Form 8949 sales (Excel)</a>` : ""}
      <a class="btn" href="/api/returns/${current.id}/software/all">All of these (ZIP)</a></div>`;
  const download = async (path, name) => {
    const fd = new FormData(); fd.append("return_id", current.id);
    const blob = await (await api(path, {method: "POST", body: fd})).blob();
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; a.click();
  };
  $("pdf").onclick = () => download("/api/export-pdf", `return-${current.id}.pdf`).catch(e => toast(e.message));
  $("pack").onclick = () => download("/api/export-evidence", `evidence-${current.id}.zip`).catch(e => toast(e.message));
}

// Bulk upload: a client list fills in each client (and their return), then documents are sorted to clients
function bulkPanel(html) { const p = $("bulk-result"); if (p) { p.innerHTML = html; p.scrollIntoView({block: "nearest"}); } }

async function importClients(file) {
  const fd = new FormData(); fd.append("file", file); fd.append("year", String(SEASON));
  const r = await (await api("/api/bulk/clients/import", {method: "POST", body: fd})).json();
  await loadReturns(); await allClients();
  bulkPanel(`<h4>Client list: ${esc(file.name)}</h4>
    <p class="src">${r.imported.filter(i => i.status === "created").length} created, ${r.imported.filter(i => i.status !== "created").length} already here${r.errors.length ? `, ${r.errors.length} row(s) not read` : ""}. Columns used: ${Object.keys(r.columns).map(esc).join(", ")}${r.ignored.length ? `; ignored: ${r.ignored.map(esc).join(", ")}` : ""}.</p>
    <table><thead><tr><th>Row</th><th>Client</th><th>Filing status</th><th>State</th><th>Result</th></tr></thead><tbody>
    ${r.imported.map(i => `<tr><td>${i.row}</td><td>${esc(i.name)}</td><td>${esc(i.filing_status.replaceAll("_", " "))}</td><td>${esc(i.state)}</td>
      <td><span class="chip ok">${i.status === "created" ? "created, with a " + i.year + " return" : i.status}</span></td></tr>`).join("")}
    ${r.errors.map(e => `<tr><td>${e.row}</td><td colspan="3" class="src">${esc(e.error)}</td><td><span class="chip warn">not read</span></td></tr>`).join("")}
    </tbody></table>`);
}

async function importPriorYear(files) {
  const fd = new FormData(); for (const f of files) fd.append("files", f); fd.append("year", String(SEASON));
  bulkPanel(`<h4>Reading ${files.length} return(s)…</h4>`);
  const r = await (await api("/api/bulk/prior-year", {method: "POST", body: fd})).json();
  await loadReturns(); await allClients();
  bulkPanel(`<h4>Last year's returns: ${r.results.length}</h4>
    <p class="src">Each client is found by SSN or name, or created, with a ${SEASON} return; their documents for this year are listed from last year's return.</p>
    <table><thead><tr><th>File</th><th>Client</th><th>Filing status</th><th class="num">Expected</th><th class="num">Not yet received</th></tr></thead><tbody>
    ${r.results.map(x => x.status === "read"
      ? `<tr><td>${esc(x.file)}</td><td>${esc(x.name)} <span class="chip ok">${x.client === "created" ? "created" : "already a client"}</span></td><td>${esc(x.filing_status.replaceAll("_", " "))}</td><td class="num">${x.expected}</td><td class="num">${x.missing}</td></tr>`
      : `<tr><td>${esc(x.file)}</td><td colspan="4" class="src">${esc(x.error)}</td></tr>`).join("")}</tbody></table>`);
}

async function uploadMany(files) {
  const fd = new FormData(); for (const f of files) fd.append("files", f); fd.append("year", String(SEASON));
  bulkPanel(`<h4>Reading ${files.length} file(s)…</h4>`);
  const r = await (await api("/api/bulk/upload", {method: "POST", body: fd})).json();
  const people = await (await api("/api/taxpayers")).json();
  await loadReturns(); await allClients();
  bulkPanel(`<h4>Bulk upload: ${r.results.length} document(s)</h4>
    <p class="src">${r.matched} sorted to their clients${r.unmatched ? `, ${r.unmatched} to assign` : ""}. Each was read and waits for review.</p>
    <table><thead><tr><th>File</th><th>Client</th><th>How it was matched</th><th>Type</th></tr></thead><tbody>
    ${r.results.map(x => x.status === "matched"
      ? `<tr><td>${esc(x.file)}</td><td>${esc(x.client)}</td><td class="src">${esc(x.matched_by)}</td><td>${esc(kind(x.type))}</td></tr>`
      : `<tr><td>${esc(x.file)}</td><td><select data-token="${esc(x.token || "")}" data-file="${esc(x.file)}" aria-label="Client for ${esc(x.file)}"><option value="">Assign to…</option>${people.map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("")}</select></td>
         <td class="src">${esc(x.reason || x.error || "")}</td><td><span class="chip warn">${x.status === "error" ? "not read" : "not matched"}</span></td></tr>`).join("")}
    </tbody></table>`);
  document.querySelectorAll("[data-token]").forEach(s => s.onchange = async () => {
    if (!s.value) return;
    const done = await (await api("/api/bulk/assign", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({token: s.dataset.token, taxpayer_id: s.value, year: SEASON, file: s.dataset.file})})).json();
    toast(`${done.file}: given to ${done.client}`); await loadReturns(); await allClients();
  });
}

// Send ticked returns to a folder (a synced OneDrive / Google Drive / SharePoint folder, a portal's folder) or Karbon
async function sendPanel() {
  const box = $("send"); if (!box) return;
  const d = await (await api("/api/destinations")).json();
  box.innerHTML = `<h4>Send to</h4>
    <p class="src">Each ticked client's IRS forms, input sheet, source documents and Form 8949 sales, in a folder per client.</p>
    <div class="row-end" style="justify-content:flex-start;gap:8px;flex-wrap:wrap">
      <select id="send-to" aria-label="Destination"><option value="folder">A folder (OneDrive, Google Drive, SharePoint or a portal's folder)</option><option value="karbon">Karbon${d.karbon.connected ? "" : " (not connected)"}</option></select>
      <input id="send-folder" list="send-found" placeholder="Folder" aria-label="Folder" style="min-width:300px">
      <datalist id="send-found">${d.folders.map(f => `<option value="${esc(f.path)}">${esc(f.provider)}</option>`).join("")}</datalist>
      <button class="btn small" id="send-go">Send ticked returns</button>
      ${d.karbon.connected ? '<span class="chip ok">Karbon connected</span>' : '<button class="btn small ghost" id="karbon-setup">Connect Karbon</button>'}</div>
    <div id="karbon-form" hidden style="margin-top:8px"><input id="karbon-token" placeholder="Bearer token (GUID)" aria-label="Karbon bearer token" style="min-width:300px">
      <input id="karbon-key" placeholder="Access key (eyJ…)" aria-label="Karbon access key" style="min-width:300px"> <button class="btn small" id="karbon-save">Save to keychain</button></div>
    <div id="send-result"></div>`;
  $("send-to").onchange = () => $("send-folder").hidden = $("send-to").value !== "folder";
  if ($("karbon-setup")) $("karbon-setup").onclick = () => $("karbon-form").hidden = false;
  if ($("karbon-save")) $("karbon-save").onclick = async () => {
    try { await api("/api/destinations/karbon", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({token: $("karbon-token").value, access_key: $("karbon-key").value})}); toast("Karbon connected"); sendPanel(); }
    catch (e) { toast(e.message); }
  };
  $("send-go").onclick = async () => {
    const ids = [...document.querySelectorAll("[data-pick]:checked")].map(c => c.dataset.pick);
    if (!ids.length) return toast("Tick the returns to send.");
    try {
      const r = await (await api("/api/bulk/send", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({return_ids: ids, to: $("send-to").value, folder: $("send-folder").value})})).json();
      $("send-result").innerHTML = `<table><thead><tr><th>Client</th><th>Result</th><th>Where</th><th class="num">Files</th></tr></thead><tbody>${r.results.map(x =>
        `<tr><td>${esc(x.client)}</td><td><span class="chip ${x.status === "sent" ? "ok" : "warn"}">${esc(x.status)}</span></td><td class="src">${esc(x.to || x.reason || "")}</td><td class="num">${(x.files || []).length}</td></tr>`).join("")}</tbody></table>`;
    } catch (e) { toast(e.message); }
  };
}

// Connected folders: OneDrive, Google Drive, or their synced folder on this computer
async function drivesPanel() {
  const box = $("drives"); if (!box) return;
  const d = await (await api("/api/drives")).json();
  const p = d.providers;
  const signin = k => p[k].configured
    ? (p[k].signed_in ? `<span class="chip ok">${esc(p[k].name)}: signed in</span>` : `<button class="btn small ghost" data-signin="${k}">Sign in to ${esc(p[k].name)}</button>`)
    : `<span class="src">${esc(p[k].name)}: set ${esc(p[k].setting)} to sign in</span>`;
  box.innerHTML = `<h4>Connected folders</h4>
    <p class="src">Documents saved to these folders are read into the right clients' returns on each sync. A OneDrive or Google Drive folder synced to this computer needs no sign-in.</p>
    <table><thead><tr><th>Source</th><th>Folder</th><th>Year</th><th>Last sync</th><th class="num">Files read</th><th></th></tr></thead><tbody>
    ${d.sources.map(s => `<tr><td>${esc(({folder: "Folder on this computer", onedrive: "OneDrive", google_drive: "Google Drive"})[s.kind])}</td>
      <td>${esc(s.location)}</td><td>${s.year}</td><td class="src">${s.last_sync ? esc(s.last_sync.slice(0, 16).replace("T", " ")) : "never"}</td>
      <td class="num">${s.files_read}${s.unmatched ? ` <span class="chip warn">${s.unmatched} unmatched</span>` : ""}</td>
      <td class="num"><button class="btn small" data-sync="${s.id}">Sync now</button></td></tr>`).join("") || `<tr><td colspan="6" class="src">No folders connected yet.</td></tr>`}
    </tbody></table>
    <div class="row-end" style="justify-content:flex-start;gap:8px;flex-wrap:wrap;margin-top:10px">
      <select id="drive-kind" aria-label="Kind of folder"><option value="folder">Folder on this computer</option><option value="onedrive">OneDrive (online)</option><option value="google_drive">Google Drive (online)</option></select>
      <input id="drive-location" list="drive-found" placeholder="Folder" aria-label="Folder" style="min-width:320px">
      <datalist id="drive-found">${d.sync_folders.map(f => `<option value="${esc(f.path)}">${esc(f.provider)}</option>`).join("")}</datalist>
      <button class="btn small" id="drive-add">Connect folder</button> ${signin("onedrive")} ${signin("google_drive")}</div>
    <div id="drive-result"></div>`;
  document.querySelectorAll("[data-signin]").forEach(b => b.onclick = async () => {
    const r = await (await api(`/api/drives/signin/${b.dataset.signin}`)).json(); location.href = r.url; });
  document.querySelectorAll("[data-sync]").forEach(b => b.onclick = async () => {
    b.disabled = true; b.textContent = "Syncing…";
    try {
      const r = await (await api(`/api/drives/${b.dataset.sync}/sync`, {method: "POST"})).json();
      await loadReturns(); await allClients();
      $("drive-result").innerHTML = `<h4>Sync: ${esc(r.source)}</h4><p class="src">${r.listed} file(s) in the folder: ${r.new_or_changed} new or changed, ${r.unchanged} already read.${r.now_matched ? ` ${r.now_matched} held earlier now match a client.` : ""} ${r.matched} sorted to their clients${r.unmatched ? `, ${r.unmatched} not matched` : ""}.</p>
        ${r.results.length ? `<table><thead><tr><th>File</th><th>Client</th><th>How it was matched</th><th>Type</th></tr></thead><tbody>${r.results.map(x =>
          `<tr><td>${esc(x.file)}</td><td>${esc(x.client || "")}</td><td class="src">${esc(x.matched_by || x.reason || x.error || "")}</td><td>${x.type ? esc(kind(x.type)) : '<span class="chip warn">not matched</span>'}</td></tr>`).join("")}</tbody></table>` : ""}`;
      $("drive-result").scrollIntoView({block: "nearest"});
    } catch (e) { toast(e.message); b.disabled = false; b.textContent = "Sync now"; }
  });
  $("drive-kind").onchange = () => $("drive-location").placeholder = $("drive-kind").value === "folder" ? "Folder" : `Folder path, e.g. Clients ${SEASON}`;
  $("drive-add").onclick = async () => {
    try {
      await api("/api/drives", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({kind: $("drive-kind").value, location: $("drive-location").value, year: SEASON})});
      toast("Folder connected"); await drivesPanel();
    } catch (e) { toast(e.message); }
  };
}

const STAGES = {needs_documents: ["needs documents", "warn"], to_review: ["to review", "warn"],
                questions: ["questions open", "warn"], ready: ["ready", "ok"], exported: ["exported", "ok"],
                error: ["error", "warn"]};

async function allClients() {
  current = null;
  document.querySelectorAll(".ret").forEach(b => b.classList.remove("on"));
  const clients = await (await api("/api/bulk/clients")).json();
  const queue = await (await api("/api/bulk/queue")).json();
  const stage = c => STAGES[c.stage] || [c.stage, "warn"];
  $("main").innerHTML = `
    <div class="head"><div><h2>All clients</h2><div class="meta">${clients.length} return${clients.length === 1 ? "" : "s"} · ${queue.length} document${queue.length === 1 ? "" : "s"} to review</div></div>
      <div style="display:flex;gap:8px"><button class="btn ghost" id="software-selected">Export for tax software</button><button class="btn" id="export-selected">Export selected</button></div></div>
    <div class="panel bulk"><div class="row-end" style="justify-content:flex-start;gap:8px;flex-wrap:wrap">
      <label class="btn ghost" for="client-list">Import client list (Excel or CSV)</label><input type="file" id="client-list" accept=".xlsx,.csv" hidden>
      <label class="btn ghost" for="prior-files">Import last year's returns (PDFs or ZIP)</label><input type="file" id="prior-files" accept=".pdf,.zip" multiple hidden>
      <label class="btn ghost" for="bulk-files">Bulk upload documents (PDFs or ZIP)</label><input type="file" id="bulk-files" accept=".pdf,.zip" multiple hidden>
      <a class="src" href="/api/bulk/template" style="align-self:center">Download the client list template</a></div>
      <div id="bulk-result"></div></div>
    <div class="panel bulk" id="drives"></div>
    <div class="panel bulk" id="send"></div>
    <div class="panel"><table><thead><tr><th><input type="checkbox" id="pick-all" aria-label="Select every ready return"></th>
      <th>Client</th><th>Year</th><th>Stage</th><th>Expected documents</th><th class="num">Refund / owed</th></tr></thead><tbody>
      ${clients.map(c => `<tr><td><input type="checkbox" data-pick="${c.return_id}" ${c.stage === "ready" || c.stage === "exported" ? "" : "disabled"} aria-label="Export ${esc(c.name)}"></td>
        <td><a href="#" data-open="${c.return_id}">${esc(c.name)}</a></td><td>${c.year}</td>
        <td><span class="chip ${stage(c)[1]}">${esc(stage(c)[0])}</span>${(c.open_questions || []).length ? ` <span class="src">${c.open_questions.length} question(s)</span>` : ""}</td>
        <td>${c.expected_from ? (c.expected_missing ? `<span class="chip warn">${c.expected_missing} not yet received</span>` : '<span class="chip ok">all received</span>') : '<span class="src">no prior-year return</span>'}</td>
        <td class="num">${c.refund_or_owed == null ? "" : c.refund_or_owed < 0 ? `owes ${money(-c.refund_or_owed)}` : `refund ${money(c.refund_or_owed)}`}</td></tr>`).join("")
        || `<tr><td colspan="6" class="src">No returns yet.</td></tr>`}</tbody></table></div>
    <h3 style="margin:18px 0 8px">Review queue</h3>
    <div class="panel"><table><thead><tr><th>Document</th><th>Client</th><th>Type</th><th class="num">Values</th><th class="num">Proposals</th></tr></thead><tbody>
      ${queue.map(d => `<tr class="click" data-queue="${d.return_id}|${d.doc_id}"><td>${esc(d.file || d.doc_id)}</td><td>${esc(d.name)}</td>
        <td>${esc(kind(d.type))}</td><td class="num">${d.values}</td><td class="num">${d.proposals}</td></tr>`).join("")
        || `<tr><td colspan="5" class="src">Nothing to review.</td></tr>`}</tbody></table></div>`;
  document.querySelectorAll("[data-open]").forEach(a => a.onclick = e => { e.preventDefault(); tab = "documents"; openReturn(a.dataset.open); });
  document.querySelectorAll("[data-queue]").forEach(tr => tr.onclick = () => {
    const [rid, doc] = tr.dataset.queue.split("|"); tab = "documents"; openDoc = doc; openReturn(rid);
  });
  // Awaited, so a result written into a panel after allClients() is never wiped by the panel drawing late
  await Promise.all([drivesPanel().catch(e => toast(e.message)), sendPanel().catch(e => toast(e.message))]);
  $("client-list").onchange = e => e.target.files[0] && importClients(e.target.files[0]).catch(err => toast(err.message));
  $("prior-files").onchange = e => e.target.files.length && importPriorYear([...e.target.files]).catch(err => toast(err.message));
  $("bulk-files").onchange = e => e.target.files.length && uploadMany([...e.target.files]).catch(err => toast(err.message));
  $("pick-all").onchange = e => document.querySelectorAll("[data-pick]:not(:disabled)").forEach(c => c.checked = e.target.checked);
  $("software-selected").onclick = async () => {
    const ids = [...document.querySelectorAll("[data-pick]:checked")].map(c => c.dataset.pick);
    if (!ids.length) return toast("Tick the returns to export.");
    const blob = await (await api("/api/bulk/software-export", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({return_ids: ids})})).blob();
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "yoraito-tax for tax software.zip"; a.click();
    toast(`Exported ${ids.length} return(s) for tax software`);
  };
  $("export-selected").onclick = async () => {
    const ids = [...document.querySelectorAll("[data-pick]:checked")].map(c => c.dataset.pick);
    if (!ids.length) return toast("Tick the ready returns to export.");
    const blob = await (await api("/api/bulk/export", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({return_ids: ids})})).blob();
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "yoraito-tax-export.zip"; a.click();
    toast(`Exported ${ids.length} return(s)`);
    allClients().catch(e => toast(e.message));
  };
}

$("all-clients").onclick = () => allClients().catch(e => toast(e.message));
$("new-return").onclick = () => $("new-dialog").showModal();
const married = () => ["married_filing_jointly", "married_filing_separately"].includes($("nr-status").value);
$("nr-status").onchange = () => { $("nr-spouse").hidden = !married(); };
$("nr-import").onclick = e => { e.preventDefault(); $("new-dialog").close(); allClients().then(() => $("client-list").click()).catch(err => toast(err.message)); };
$("new-form").onsubmit = async e => {
  if (e.submitter && e.submitter.value === "cancel") return;
  e.preventDefault();                                                      // closed below, once the client is saved
  const tp = new FormData();
  tp.append("first_name", $("nr-first").value); tp.append("last_name", $("nr-last").value); tp.append("filing_status", $("nr-status").value);
  tp.append("state", $("nr-state").value);
  for (const [k, id] of [["ssn", "nr-ssn"], ["address", "nr-address"], ["city", "nr-city"], ["zip_code", "nr-zip"]]) tp.append(k, $(id).value);
  if (married()) for (const [k, id] of [["spouse_first_name", "nr-sfirst"], ["spouse_last_name", "nr-slast"], ["spouse_ssn", "nr-sssn"]]) tp.append(k, $(id).value);
  let taxpayer;
  try { taxpayer = await (await api("/api/taxpayer", {method: "POST", body: tp})).json(); }
  catch (err) { toast(err.message); return; }                                // the dialog stays open with what was typed
  $("new-dialog").close();
  const rf = new FormData(); rf.append("taxpayer_id", taxpayer.id); rf.append("year", $("nr-year").value); rf.append("filing_status", $("nr-status").value);
  const created = await (await api("/api/return", {method: "POST", body: rf})).json();
  tab = "documents"; await loadReturns(created.id);
};

/* AI settings: choose a provider without editing environment variables. */
async function refreshAiStatus() {
  try {
    const s = await (await api("/api/ai/settings")).json();
    const badge = $("ai-status");
    if (badge) badge.textContent = s.configured ? "AI: on" : "AI: off";
  } catch (e) { /* leave the default off label */ }
}
function syncAiFields() {
  const p = $("ai-provider").value, off = p === "off";
  $("ai-model").disabled = off;
  $("ai-key").disabled = off;
  $("ai-base").disabled = off || p === "anthropic";
  $("ai-base-field").hidden = off || p === "anthropic";
  $("ai-base").placeholder = p === "ollama" ? "http://localhost:11434/v1" : "https://api.openai.com/v1";
}
async function showAiSettings() {
  let s;
  try { s = await (await api("/api/ai/settings")).json(); } catch (e) { toast(e.message); return; }
  $("ai-provider").value = s.provider || "auto";
  $("ai-model").value = s.provider === "off" ? "" : (s.model || "");
  $("ai-base").value = s.base_url || "";
  $("ai-key").value = "";
  $("ai-key").placeholder = s.api_key_saved ? "Saved - leave blank to keep it" : (s.provider === "ollama" ? "Not needed for Ollama" : "Paste API key");
  $("ai-msg").textContent = s.configured ? `AI is on (${s.active_provider || s.provider}${s.model ? " - " + s.model : ""}).` : (s.hint || "");
  syncAiFields();
  $("ai-dialog").showModal();
}
$("ai-settings-btn").onclick = showAiSettings;
$("ai-provider").onchange = syncAiFields;
$("ai-cancel").onclick = () => $("ai-dialog").close();
$("ai-form").onsubmit = async e => {
  e.preventDefault();
  const button = $("ai-save"); button.disabled = true; $("ai-msg").textContent = "Saving...";
  try {
    const r = await api("/api/ai/settings", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({provider: $("ai-provider").value, model: $("ai-model").value.trim(),
        base_url: $("ai-base").value.trim(), api_key: $("ai-key").value})});
    if (!r.ok) { const d = await r.json().catch(() => ({})); throw new Error(d.detail || r.statusText); }
    $("ai-dialog").close(); await refreshAiStatus();
    toast("AI settings saved");
    if (tab === "ask" && current) render();
  } catch (err) { $("ai-msg").textContent = err.message; }
  finally { button.disabled = false; }
};
refreshAiStatus();

api("/api/health").then(r => r.json()).then(h => {
  if (h.season_year) { SEASON = h.season_year; if ($("nr-year")) $("nr-year").value = SEASON; }
}).catch(() => {});
loadReturns().catch(e => toast(e.message));
if (new URLSearchParams(location.search).get("connected")) {     // back from OneDrive / Google Drive sign-in
  history.replaceState(null, "", "/"); allClients().then(() => toast("Signed in")).catch(e => toast(e.message));
}

/* Client details: name, SSN, address and spouse for page 1 of the 1040. SSNs come back masked only. */
async function openClientDetails() {
  const d = await (await api(`/api/taxpayers/${current.taxpayer_id}`)).json();
  for (const [id, k] of [["cd-first", "first_name"], ["cd-last", "last_name"], ["cd-address", "address"], ["cd-city", "city"],
    ["cd-state", "state"], ["cd-zip", "zip"], ["cd-sfirst", "spouse_first_name"], ["cd-slast", "spouse_last_name"]]) $(id).value = d[k] || "";
  $("cd-ssn").value = ""; $("cd-ssn").placeholder = d.ssn_masked || "123-45-6789";
  $("cd-sssn").value = ""; $("cd-sssn").placeholder = d.spouse_ssn_masked || "123-45-6789";
  $("client-dialog").showModal();
}
$("client-form").onsubmit = async e => {
  if (e.submitter && e.submitter.value === "cancel") return;
  e.preventDefault();
  const f = new FormData();
  for (const [k, id] of [["first_name", "cd-first"], ["last_name", "cd-last"], ["ssn", "cd-ssn"], ["address", "cd-address"], ["city", "cd-city"],
    ["state", "cd-state"], ["zip_code", "cd-zip"], ["spouse_first_name", "cd-sfirst"], ["spouse_last_name", "cd-slast"], ["spouse_ssn", "cd-sssn"]]) f.append(k, $(id).value);
  try { await api(`/api/taxpayers/${current.taxpayer_id}`, {method: "POST", body: f}); }
  catch (err) { toast(err.message); return; }
  $("client-dialog").close(); toast("Client details saved");
  await loadReturns(current.id);
};
