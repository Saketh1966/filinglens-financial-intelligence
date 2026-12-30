# CV Evidence — Project 06: FilingLens (Public Company Financial Intelligence)

- **Repository**: `https://github.com/Saketh1966/filinglens-financial-intelligence` (private)
- **Role / Track**: Analyst (`B5`)
- **Status**: `COMPLETE`
- **Implementation Commit SHA**: `4da150b8e4782a36da36cd5c6cf6581c4032e0ae`
- **AI-Assisted Build Attribution**: Engineered with Antigravity AI coding assistance; all SEC EDGAR ingestion counts, reconciliation results, point-in-time audits, tests, and Playwright UI screenshot verified directly from repository outputs.

## Grounded Resume Bullets (<= 115 chars each)

1. `Ingested 5,318 SEC EDGAR 10-K/10-K/A XBRL facts across 20 peers into DuckDB with point-in-time filtering` (104 chars)
2. `Reconciled 120 raw SEC filing cases (100% match, 0% median BS error, 0 leaks) and flagged 59 restated items` (105 chars)
3. `Built FastAPI/Plotly intelligence dashboard, MAD-Z anomaly scan & Excel export (3/3 pytest, 26 UI SVGs)` (103 chars)

## Traceable Evidence & Artifacts

- **Dataset & Policy Compliance**: `reports/data_card.md` — SEC EDGAR Public XBRL API (`Public Domain`), declared `User-Agent`, `20` US software/cloud/semiconductor tickers (`MSFT` through `ADP`), `5,318` 10-K/10-K/A observations, `150` normalized annual statements, `59` comparative/restatement deltas detected.
- **Reconciliation & Performance Benchmark**: `reports/benchmark.json` & `reports/benchmark.md`:
  - Independent Raw SEC JSON Reconciliation (`N=120`): `120/120` matched (`1.0000` mapping accuracy, `1.0000` accession provenance rate)
  - Balance Sheet Identity (`150` rows): Median relative error `0.000000`, Max relative error `0.012605`
  - Point-in-Time Date Leakage Audit (`30` historical pre-restatement probes): `0` future leaks
  - Anomaly Audit: Fixed Threshold `24` flags vs Cross-Sectional Robust MAD-Z `40` flags
  - DuckDB Latency: Peer Snapshot `p50=45.10 ms` / `p95=55.52 ms` | Company History `p50=39.29 ms` / `p95=44.07 ms`
- **Verification**: `reports/test_results.txt` (`ruff check .` 0 errors, `pytest -v` 3/3 passed in `3.67s`, Playwright E2E `peer_rows=20, plotly_svgs=26, console_errors=0, page_errors=0`) & `reports/ui_dashboard.png`.
- **CI Workaround Note**: GitHub Actions workflow template lives at `ci/github-actions-ci.yml` because the active `gh` token lacks `workflow` scope.
