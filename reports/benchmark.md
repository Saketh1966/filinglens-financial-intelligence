# FilingLens Benchmark & Reconciliation Report

- **Universe**: `20` US SEC EDGAR filers (`150` company-fiscal-year statements, `5,318` 10-K/10-K/A observations)
- **Independent Fact Reconciliation (`N=120` random SEC JSON cases)**: `120/120` exact/tolerance matches (**Mapping Accuracy = `1.0000`**, **Provenance Rate = `1.0000`**)
- **Balance Sheet Identity (`|Assets - (Liab + Equity)| / Assets`)**: Checked on `150` rows — Median Rel Error = `0.000000`, Max Rel Error = `0.012605`
- **Restatement & Anomaly Audit**: `59` comparative/restated facts detected (`first_val != latest_val`); Fixed Threshold flags = `24` vs Cross-Sectional Robust MAD-Z flags = `40`
- **Point-in-Time Date Leakage Check**: `30` historical pre-restatement probes tested -> **`0` future leaks detected**
- **DuckDB Query Latency**: Peer Snapshot `p50=45.10ms`, `p95=55.52ms` | Company History `p50=39.29ms`, `p95=44.07ms`

## Documented Mapping Limits & Scope
- SEC companyfacts occasionally omit standalone Liabilities when filers tag only LiabilitiesAndStockholdersEquity; BS identity uses LiabilitiesAndStockholdersEquity fallback when Liabilities is absent.
- Fiscal-year bucketing uses period_end month == 1 shift to prior nominal year (e.g. NVDA/CRM/PANW January ends), so fiscal calendars ending in May/June align under calendar year of period_end.
- Pro-forma stress scenarios are deterministic sensitivities only and do not model debt covenants or equity valuation.
