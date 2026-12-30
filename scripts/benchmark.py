"""Reconcile >=100 fact/statement cases against raw SEC JSONs, verify point-in-time & latency benchmarks."""

from __future__ import annotations

import json
import random
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from source.filinglens.config import load_config
from source.filinglens.mart import FilingLensMart
from source.filinglens.xbrl_mapping import METRIC_TAG_PRIORITY, sec_filing_url

RECONCILED_METRICS = ["revenue", "operating_income", "net_income", "total_assets", "stockholders_equity", "operating_cash_flow"]


def independent_raw_lookup(raw_facts: dict[str, Any], metric: str, target_end: str, cik: str) -> dict[str, Any] | None:
    """Directly read raw SEC companyfacts JSON without calling mart normalization code."""
    us_gaap = (raw_facts.get("facts") or {}).get("us-gaap") or {}
    for tag in METRIC_TAG_PRIORITY[metric]:
        concept = us_gaap.get(tag)
        if not concept:
            continue
        usd = (concept.get("units") or {}).get("USD") or []
        cands = []
        for item in usd:
            if item.get("form") not in {"10-K", "10-K/A"}:
                continue
            end_s = str(item.get("end") or "")[:10]
            if end_s != target_end:
                continue
            start_s = item.get("start")
            if metric in {"revenue", "operating_income", "net_income", "operating_cash_flow"}:
                if not start_s:
                    continue
                days = (date.fromisoformat(end_s) - date.fromisoformat(start_s[:10])).days
                if not (300 <= days <= 385):
                    continue
                if str(item.get("fp") or "FY") not in {"FY", ""}:
                    continue
            cands.append((str(item.get("filed") or "")[:10], str(item.get("accn") or ""), float(item["val"]), tag))
        if cands:
            cands.sort(key=lambda x: (x[0], x[1]))
            filed, accn, val, chosen_tag = cands[-1]
            return {
                "val": val,
                "accn": accn,
                "filed": filed,
                "tag": chosen_tag,
                "url": sec_filing_url(cik, accn),
            }
    return None


def main() -> None:
    rng = random.Random(42)
    cfg = load_config(ROOT / "config" / "default.yaml")
    mart = FilingLensMart(ROOT / "artifacts" / "filinglens.duckdb")

    manifest = json.loads((ROOT / "data" / "raw" / "sec_manifest.json").read_text(encoding="utf-8"))
    raw_by_ticker = {}
    for m in manifest:
        fp = ROOT / "data" / "raw" / "companyfacts" / f"CIK{m['cik']}.json"
        raw_by_ticker[m["ticker"]] = json.loads(fp.read_text(encoding="utf-8"))

    # Collect all normalized rows across all 20 companies
    all_rows = []
    for m in manifest:
        all_rows.extend(mart.get_company_history(m["ticker"]))

    # Construct 120 reconciliation cases directly against raw SEC EDGAR JSONs
    candidate_cases = []
    for row in all_rows:
        for metric in RECONCILED_METRICS:
            if row.get(metric) is not None:
                candidate_cases.append((row, metric))
    rng.shuffle(candidate_cases)
    selected_cases = candidate_cases[:120]

    matched = 0
    provenance_valid = 0
    mismatches = []
    for row, metric in selected_cases:
        tk = row["ticker"]
        cik = row["cik"]
        raw = independent_raw_lookup(raw_by_ticker[tk], metric, row["period_end"], cik)
        mart_val = float(row[metric])
        if row.get("primary_accession") and str(row.get("source_url", "")).startswith("https://www.sec.gov/Archives/edgar/data/"):
            provenance_valid += 1
        if raw is not None and abs(mart_val - raw["val"]) <= max(1.0, 1e-4 * abs(raw["val"])):
            matched += 1
        else:
            mismatches.append({"ticker": tk, "fy": row["fiscal_year"], "metric": metric, "mart": mart_val, "raw": raw})

    # Balance-sheet reconciliation audit
    bs_errs = [abs(r["bs_reconciliation_rel_err"]) for r in all_rows if r.get("bs_reconciliation_rel_err") is not None]
    bs_checked = len(bs_errs)

    # Point-in-time date leakage audit: test every restatement event with cutoff = day BEFORE latest filing
    restatements = mart.get_restatements(limit=50)
    future_leaks = 0
    pit_probes = 0
    for rest in restatements[:30]:
        latest_filed = str(rest["latest_filed_date"])
        first_filed = str(rest["first_filed_date"])
        if latest_filed > first_filed:
            pit_probes += 1
            facts_at_first = mart.query_point_in_time_facts(rest["ticker"], int(rest["fiscal_year"]), first_filed)
            obs = facts_at_first.get(rest["metric"])
            if obs is None or obs.filed_date > first_filed or abs(obs.val - float(rest["first_val"])) > max(1.0, 1e-4 * abs(float(rest["first_val"]))):
                future_leaks += 1

    # Query latency benchmark (DuckDB peer snapshot + company detail queries)
    lats_peer, lats_company = [], []
    tickers = [m["ticker"] for m in manifest]
    for _ in range(30):
        t0 = time.perf_counter()
        mart.get_peer_snapshot()
        lats_peer.append((time.perf_counter() - t0) * 1000.0)
        tk = rng.choice(tickers)
        t1 = time.perf_counter()
        mart.get_company_history(tk)
        lats_company.append((time.perf_counter() - t1) * 1000.0)

    audit = json.loads((ROOT / "artifacts" / "ingest_audit.json").read_text(encoding="utf-8"))
    benchmark = {
        "universe": cfg.universe.sector,
        "companies": audit["companies_ingested"],
        "annual_rows": audit["annual_statement_rows"],
        "fact_observations": audit["fact_observations"],
        "reconciliation_eval": {
            "cases_audited": len(selected_cases),
            "cases_matched": matched,
            "mapping_accuracy": round(matched / max(len(selected_cases), 1), 4),
            "source_provenance_rate": round(provenance_valid / max(len(selected_cases), 1), 4),
            "bs_rows_checked": bs_checked,
            "median_bs_rel_err": round(float(np.median(bs_errs)) if bs_errs else 0.0, 6),
            "max_bs_rel_err": round(float(np.max(bs_errs)) if bs_errs else 0.0, 6),
            "sample_mismatches": mismatches[:5],
        },
        "restatement_and_anomaly_audit": {
            "restated_facts_detected": audit["restatements_detected"],
            "threshold_anomaly_flags": audit["threshold_anomaly_flags"],
            "robust_mad_anomaly_flags": audit["robust_mad_anomaly_flags"],
        },
        "point_in_time_check": {
            "probes_tested": pit_probes,
            "future_leaks_detected": future_leaks,
        },
        "latency_ms": {
            "peer_snapshot_p50": round(float(np.percentile(lats_peer, 50)), 2),
            "peer_snapshot_p95": round(float(np.percentile(lats_peer, 95)), 2),
            "company_history_p50": round(float(np.percentile(lats_company, 50)), 2),
            "company_history_p95": round(float(np.percentile(lats_company, 95)), 2),
        },
        "failure_modes_and_limits": [
            "SEC companyfacts occasionally omit standalone Liabilities when filers tag only LiabilitiesAndStockholdersEquity; BS identity uses LiabilitiesAndStockholdersEquity fallback when Liabilities is absent.",
            "Fiscal-year bucketing uses period_end month == 1 shift to prior nominal year (e.g. NVDA/CRM/PANW January ends), so fiscal calendars ending in May/June align under calendar year of period_end.",
            "Pro-forma stress scenarios are deterministic sensitivities only and do not model debt covenants or equity valuation.",
        ],
    }

    rep_dir = ROOT / "reports"
    rep_dir.mkdir(parents=True, exist_ok=True)
    (rep_dir / "benchmark.json").write_text(json.dumps(benchmark, indent=2), encoding="utf-8")

    md = f"""# FilingLens Benchmark & Reconciliation Report

- **Universe**: `{benchmark['companies']}` US SEC EDGAR filers (`{benchmark['annual_rows']}` company-fiscal-year statements, `{benchmark['fact_observations']:,}` 10-K/10-K/A observations)
- **Independent Fact Reconciliation (`N={len(selected_cases)}` random SEC JSON cases)**: `{matched}/{len(selected_cases)}` exact/tolerance matches (**Mapping Accuracy = `{benchmark['reconciliation_eval']['mapping_accuracy']:.4f}`**, **Provenance Rate = `{benchmark['reconciliation_eval']['source_provenance_rate']:.4f}`**)
- **Balance Sheet Identity (`|Assets - (Liab + Equity)| / Assets`)**: Checked on `{bs_checked}` rows — Median Rel Error = `{benchmark['reconciliation_eval']['median_bs_rel_err']:.6f}`, Max Rel Error = `{benchmark['reconciliation_eval']['max_bs_rel_err']:.6f}`
- **Restatement & Anomaly Audit**: `{audit['restatements_detected']}` comparative/restated facts detected (`first_val != latest_val`); Fixed Threshold flags = `{audit['threshold_anomaly_flags']}` vs Cross-Sectional Robust MAD-Z flags = `{audit['robust_mad_anomaly_flags']}`
- **Point-in-Time Date Leakage Check**: `{pit_probes}` historical pre-restatement probes tested -> **`{future_leaks}` future leaks detected**
- **DuckDB Query Latency**: Peer Snapshot `p50={benchmark['latency_ms']['peer_snapshot_p50']:.2f}ms`, `p95={benchmark['latency_ms']['peer_snapshot_p95']:.2f}ms` | Company History `p50={benchmark['latency_ms']['company_history_p50']:.2f}ms`, `p95={benchmark['latency_ms']['company_history_p95']:.2f}ms`

## Documented Mapping Limits & Scope
- {benchmark['failure_modes_and_limits'][0]}
- {benchmark['failure_modes_and_limits'][1]}
- {benchmark['failure_modes_and_limits'][2]}
"""
    (rep_dir / "benchmark.md").write_text(md, encoding="utf-8")
    print(f"Benchmark saved -> {rep_dir / 'benchmark.md'} (matched={matched}/{len(selected_cases)}, leaks={future_leaks})")


if __name__ == "__main__":
    main()
