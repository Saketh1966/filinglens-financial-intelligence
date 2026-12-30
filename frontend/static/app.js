let currentTicker = "MSFT";
let allPeers = [];

function fmtPct(v) {
  return v == null ? "UNKNOWN" : `${(v * 100).toFixed(1)}%`;
}

function fmtUsdB(v) {
  return v == null ? "UNKNOWN" : `$${(v / 1e9).toFixed(2)}B`;
}

function fmtDiffM(v) {
  return v == null ? "UNKNOWN" : `$${(v / 1e6).toFixed(2)}M`;
}

async function loadSummary() {
  const res = await fetch("/api/summary");
  const d = await res.json();
  document.getElementById("kpiCompanies").textContent = d.companies_count ?? "0";
  document.getElementById("kpiFacts").textContent = (d.audit?.fact_observations ?? 0).toLocaleString();
  document.getElementById("kpiRestated").textContent = d.restatements_count ?? "0";
  const b = d.benchmark || {};
  document.getElementById("kpiMappingAcc").textContent =
    b.reconciliation_eval ? `${(b.reconciliation_eval.mapping_accuracy * 100).toFixed(1)}%` : "—";
  document.getElementById("kpiBsErr").textContent =
    b.reconciliation_eval ? `${(b.reconciliation_eval.max_bs_rel_err * 100).toFixed(4)}%` : "—";
  document.getElementById("kpiLeakage").textContent =
    b.point_in_time_check ? `${b.point_in_time_check.future_leaks_detected} leaks` : "—";
}

async function loadPeers() {
  const res = await fetch("/api/peers");
  const d = await res.json();
  allPeers = d.peers || [];
  const tbody = document.getElementById("peerTableBody");
  const sel = document.getElementById("tickerSelect");
  sel.innerHTML = allPeers.map((p) => `<option value="${p.ticker}">${p.ticker}</option>`).join("");
  if (allPeers.some((p) => p.ticker === currentTicker)) {
    sel.value = currentTicker;
  } else if (allPeers.length) {
    currentTicker = allPeers[0].ticker;
    sel.value = currentTicker;
  }

  tbody.innerHTML = allPeers.map((p) => {
    const thrBadge = p.anomaly_flag_threshold ? `<span class="badge badge-warn">THR</span>` : `<span class="badge badge-ok">OK</span>`;
    const madBadge = p.anomaly_flag_robust ? `<span class="badge badge-bad">MAD-Z</span>` : `<span class="badge badge-ok">NORM</span>`;
    return `
      <tr class="clickable" onclick="selectCompany('${p.ticker}')">
        <td><strong>${p.ticker}</strong></td>
        <td>FY${p.fiscal_year}</td>
        <td>${fmtUsdB(p.revenue)}</td>
        <td>${fmtPct(p.gross_margin)}</td>
        <td>${fmtPct(p.operating_margin)}</td>
        <td>${fmtPct(p.fcf_margin)}</td>
        <td>${p.cash_conversion == null ? "UNKNOWN" : p.cash_conversion.toFixed(2) + "x"}</td>
        <td>${fmtDiffM(p.bs_reconciliation_diff)}</td>
        <td>${p.restated_metric_count}</td>
        <td>${thrBadge} ${madBadge}</td>
        <td><a href="${p.source_url}" target="_blank" rel="noopener">SEC 10-K</a></td>
      </tr>
    `;
  }).join("");

  const validScatter = allPeers.filter((p) => p.operating_margin != null && p.fcf_margin != null);
  Plotly.newPlot("peerScatterChart", [{
    x: validScatter.map((p) => p.operating_margin * 100),
    y: validScatter.map((p) => p.fcf_margin * 100),
    text: validScatter.map((p) => `${p.ticker} (FY${p.fiscal_year})`),
    mode: "markers+text",
    textposition: "top center",
    marker: { size: validScatter.map((p) => Math.max(10, Math.sqrt((p.revenue || 1e9) / 1e9) * 3.2)), color: "#1d4ed8", opacity: 0.8 },
    type: "scatter"
  }], {
    margin: { t: 16, r: 16, b: 44, l: 50 },
    xaxis: { title: "Operating Margin (%)" },
    yaxis: { title: "FCF Margin (%)" }
  }, { responsive: true });
}

async function selectCompany(ticker) {
  currentTicker = ticker;
  document.getElementById("tickerSelect").value = ticker;
  const res = await fetch(`/api/company/${encodeURIComponent(ticker)}`);
  const d = await res.json();
  const hist = (d.history || []).slice().sort((a, b) => a.fiscal_year - b.fiscal_year);
  if (hist.length) {
    document.getElementById("scenFy").value = hist[hist.length - 1].fiscal_year;
  }
  document.getElementById("companyChartTitle").textContent = `${ticker} — Revenue & Free Cash Flow ($B)`;

  Plotly.newPlot("companyHistoryChart", [
    { x: hist.map((r) => `FY${r.fiscal_year}`), y: hist.map((r) => (r.revenue || 0) / 1e9), name: "Revenue ($B)", type: "bar", marker: { color: "#1d4ed8" } },
    { x: hist.map((r) => `FY${r.fiscal_year}`), y: hist.map((r) => (r.free_cash_flow || 0) / 1e9), name: "Free Cash Flow ($B)", type: "scatter", mode: "lines+markers", line: { color: "#15803d", width: 3 } }
  ], {
    margin: { t: 14, r: 14, b: 38, l: 48 },
    legend: { orientation: "h", y: 1.12 }
  }, { responsive: true });

  renderNotes(d.notes || []);
}

function renderNotes(notes) {
  const box = document.getElementById("notesList");
  if (!notes.length) {
    box.textContent = "No analyst notes logged for this ticker yet.";
    return;
  }
  box.innerHTML = notes.map((n) => `
    <div style="border-bottom:1px solid #e2e8f0; padding:6px 0;">
      <strong>${n.ticker}</strong> [${n.category}] · ${n.author} (${n.created_at})
      <div>${n.note}</div>
    </div>
  `).join("");
}

document.getElementById("tickerSelect").addEventListener("change", (e) => selectCompany(e.target.value));
document.getElementById("exportExcelBtn").addEventListener("click", () => {
  window.location.href = `/api/export/excel?ticker=${encodeURIComponent(currentTicker)}`;
});

document.getElementById("scenarioForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    ticker: currentTicker,
    fiscal_year: Number(document.getElementById("scenFy").value),
    revenue_shock_pct: Number(document.getElementById("scenRev").value),
    margin_shock_bps: Number(document.getElementById("scenMargin").value),
    interest_rate_shock_bps: Number(document.getElementById("scenRate").value),
  };
  const res = await fetch("/api/scenario", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const d = await res.json();
  document.getElementById("scenarioResult").innerHTML = `
    <div class="badge badge-warn">${d.label}</div>
    <div style="margin-top:6px;">
      <strong>${d.ticker} FY${d.fiscal_year}</strong>:
      Revenue ${fmtUsdB(d.baseline_revenue_usd)} → <strong>${fmtUsdB(d.stressed_revenue_usd)}</strong> |
      Op Margin ${(d.baseline_operating_margin * 100).toFixed(1)}% → <strong>${(d.stressed_operating_margin * 100).toFixed(1)}%</strong> |
      Stressed EBIT: <strong>${fmtUsdB(d.stressed_operating_income_usd)}</strong>
    </div>
  `;
});

document.getElementById("noteForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  await fetch("/api/notes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ticker: currentTicker,
      fiscal_year: Number(document.getElementById("scenFy").value),
      category: document.getElementById("noteCategory").value,
      author: document.getElementById("noteAuthor").value,
      note: document.getElementById("noteText").value,
    }),
  });
  await selectCompany(currentTicker);
});

(async () => {
  await loadSummary();
  await loadPeers();
  await selectCompany(currentTicker);
})();
