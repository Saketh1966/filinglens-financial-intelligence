# FilingLens Data Card — SEC EDGAR XBRL Company Facts

## Source & Policy Compliance
- **Source**: SEC EDGAR Public XBRL API (`https://www.sec.gov/search-filings/edgar-application-programming-interfaces`)
- **License / Terms**: Public U.S. SEC EDGAR Filings (Public Domain) (fetched with declared User-Agent `FilingLens-Portfolio-Research/1.0 (saketh.research@example.org)` at `<= 3 req/s`)
- **Ingestion Timestamp (UTC)**: `2026-12-30T11:07:17+00:00`
- **Universe Size**: `20` comparable US software, cloud & semiconductor companies
- **Total 10-K/10-K/A Observations Cached**: `5,318`
- **Normalized Company-Fiscal-Year Rows**: `150`
- **Detected Comparative/Restated Facts (`latest != first`)**: `59`
- **Anomaly Flags (Fixed Threshold vs Robust MAD-Z)**: `24` vs `40`

## Company Manifest

| Ticker | CIK | Entity Name | SIC | Facts JSON Bytes | SHA-256 Prefix |
|---|---|---|---|---:|---|
| `MSFT` | `0000789019` | MICROSOFT CORP | `7372` | `4,938,072` | `8c1903c041f5c27e...` |
| `AAPL` | `0000320193` | Apple Inc. | `3571` | `3,859,564` | `f085735b4d08fb11...` |
| `ORCL` | `0001341439` | ORACLE CORP | `7372` | `4,016,780` | `715c9a7a161d9f14...` |
| `CRM` | `0001108524` | Salesforce, Inc. | `7372` | `4,797,628` | `b3dcfe9190ea3876...` |
| `ADBE` | `0000796343` | ADOBE INC. | `7372` | `4,334,956` | `86a5689aa9aa7b0f...` |
| `NOW` | `0001373715` | ServiceNow, Inc. | `7372` | `3,321,069` | `427e2a9a58b944b3...` |
| `INTU` | `0000896878` | INTUIT INC. | `7372` | `4,471,064` | `15b91e0ad3c1ed3f...` |
| `PANW` | `0001327567` | Palo Alto Networks Inc | `3577` | `3,223,708` | `9be33326fbb9c4c7...` |
| `CRWD` | `0001535527` | CrowdStrike Holdings, Inc. | `7372` | `2,036,975` | `548a35b1b41837c6...` |
| `DDOG` | `0001561550` | Datadog, Inc. | `7372` | `1,628,725` | `fb081a2414449772...` |
| `WDAY` | `0001327811` | Workday, Inc. | `7374` | `3,400,335` | `f3ab5b80cb551042...` |
| `IBM` | `0000051143` | INTERNATIONAL BUSINESS MACHINES CORP | `3570` | `5,720,816` | `8f580c3d1b6b9b0e...` |
| `CSCO` | `0000858877` | CISCO SYSTEMS, INC. | `3576` | `6,243,962` | `116df5651469d305...` |
| `NVDA` | `0001045810` | NVIDIA CORP | `3674` | `4,146,627` | `7988499a02062e73...` |
| `AMD` | `0000002488` | ADVANCED MICRO DEVICES INC | `3674` | `3,733,700` | `dcde3491321ccee8...` |
| `AVGO` | `0001730168` | Broadcom Inc. | `3674` | `2,436,735` | `41cb318ed73daae2...` |
| `QCOM` | `0000804328` | QUALCOMM INC/DE | `3663` | `4,438,530` | `8815957bbed4b0e3...` |
| `TXN` | `0000097476` | TEXAS INSTRUMENTS INC | `3674` | `3,695,696` | `5ac0e3044f2368fe...` |
| `ACN` | `0001467373` | Accenture plc | `7389` | `4,551,194` | `aafa8f1a1fa49d7a...` |
| `ADP` | `0000008670` | AUTOMATIC DATA PROCESSING INC | `7374` | `4,946,996` | `07750ac1435f5c45...` |

## Scope & Advisory Disclaimer
- Educational/analytical decision-support only; **no investment recommendations or return guarantees**.
- Missing XBRL tags remain `NULL`/`UNKNOWN` rather than guessed or zero-imputed.
