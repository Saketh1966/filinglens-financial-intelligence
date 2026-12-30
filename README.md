# FilingLens — Public Company Financial Intelligence

> **Analytical Decision-Support Only**: FilingLens ingests official U.S. SEC EDGAR XBRL filings (`10-K` / `10-K/A`) with point-in-time (`filed_date <= as_of_date`) constraints, accounting reconciliation, comparative restatement detection, and Excel statement exports. It provides **no investment recommendations or return guarantees**; missing XBRL tags remain `UNKNOWN`.

## Architecture & Pipeline

1. **SEC EDGAR Compliant Fetcher (`scripts/fetch_edgar.py`)**
   - Fetches official `companyfacts` and `submissions` JSON via SEC EDGAR public APIs with a declared `User-Agent` and `0.35s` request pacing across `20` comparable US Enterprise Software, Cloud & Semiconductor companies (`MSFT`, `AAPL`, `ORCL`, `CRM`, `ADBE`, `NOW`, `INTU`, `PANW`, `CRWD`, `DDOG`, `WDAY`, `IBM`, `CSCO`, `NVDA`, `AMD`, `AVGO`, `QCOM`, `TXN`, `ACN`, `ADP`).
2. **XBRL Tag Mapping, Point-in-Time Filtering & Restatement Audit (`source/filinglens/xbrl_mapping.py`, `source/filinglens/mart.py`)**
   - Normalizes 300–385 day annual duration statements vs instant balance sheet items using prioritized US-GAAP tags (`RevenueFromContractWithCustomerExcludingAssessedTax` -> `Revenues` -> `SalesRevenueNet`, etc.), keeping custom/legacy tag lineage observable.
   - Detects comparative re-reporting / restatements (`first_filed_val` vs `latest_filed_val`) across `59` revised fact entries and ensures `query_point_in_time_facts(ticker, fy, as_of)` strictly filters `filed_date <= as_of`.
   - Verifies balance sheet identity (`|Assets - (Liabilities + Equity)|` / `Assets`, falling back to `LiabilitiesAndStockholdersEquity` where standalone `Liabilities` is omitted) and compares cross-sectional robust MAD-Z anomaly detection (`40` flags) against fixed margins/leverage thresholds (`24` flags).
3. **Interactive Plotly Dashboard, Stress Sensitivity & Multi-Sheet Excel Pack (`source/filinglens/api.py`, `frontend/`)**
   - FastAPI + offline Plotly dashboard (`reports/ui_dashboard.png`), pro-forma sensitivity scenario calculator (`SIMULATED_SCENARIO_ONLY`), persisted analyst review notes, and downloadable multi-sheet `.xlsx` (`Peer_Comparison`, `Annual_Statements`, `Restatements_Audit`, `XBRL_Tag_Lineage`).

## Verified Benchmark & Reconciliation (`reports/benchmark.md`, `reports/benchmark.json`)

- **Universe**: `20` SEC EDGAR filers | `5,318` 10-K/10-K/A observations | `150` annual statement rows
- **Independent Fact Reconciliation (`N=120` raw SEC JSON cases)**: `120/120` exact/tolerance match (`1.0000` mapping accuracy, `1.0000` SEC accession provenance rate)
- **Balance Sheet Identity Error (`150` rows)**: Median relative error `0.000000`, Max relative error `0.012605`
- **Restatement Audit & Anomaly Comparison**: `59` restated/comparative facts; Fixed threshold `24` flags vs Robust MAD-Z `40` flags
- **Point-in-Time Leakage Audit (`30` pre-restatement probes)**: `0` future-dated leaks
- **DuckDB Latency**: Peer Snapshot `p50=45.10 ms` / `p95=55.52 ms` | Company History `p50=39.29 ms` / `p95=44.07 ms`

## Quickstart

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\fetch_edgar.py
.\.venv\Scripts\python.exe scripts\ingest.py
.\.venv\Scripts\python.exe scripts\benchmark.py
.\.venv\Scripts\python.exe -m uvicorn source.filinglens.api:app --host 127.0.0.1 --port 8000
```
