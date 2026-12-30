"""Ingest SEC EDGAR XBRL facts into FilingLens DuckDB mart and generate reports/data_card.md."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from source.filinglens.config import load_config
from source.filinglens.mart import FilingLensMart
from source.filinglens.schemas import FactObservation
from source.filinglens.xbrl_mapping import parse_company_facts


def main() -> None:
    cfg = load_config(ROOT / "config" / "default.yaml")
    manifest_path = ROOT / "data" / "raw" / "sec_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError("Missing data/raw/sec_manifest.json; run scripts/fetch_edgar.py first.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    all_obs: list[FactObservation] = []
    for comp in manifest:
        fact_path = ROOT / "data" / "raw" / "companyfacts" / f"CIK{comp['cik']}.json"
        raw_facts = json.loads(fact_path.read_text(encoding="utf-8"))
        obs = parse_company_facts(
            raw_facts,
            ticker=comp["ticker"],
            cik=comp["cik"],
            min_fy=cfg.universe.min_fy,
            max_fy=cfg.universe.max_fy,
        )
        all_obs.extend(obs)

    mart = FilingLensMart(ROOT / "artifacts" / "filinglens.duckdb")
    audit = mart.ingest_observations(
        manifest=manifest,
        observations=all_obs,
        mad_z_threshold=cfg.anomaly.mad_z_threshold,
        fixed_op_margin_floor=cfg.anomaly.fixed_op_margin_floor,
        fixed_leverage_ceiling=cfg.anomaly.fixed_leverage_ceiling,
    )
    audit["ingested_at_utc"] = datetime.now(UTC).isoformat(timespec="seconds")

    audit_path = ROOT / "artifacts" / "ingest_audit.json"
    audit_path.write_text(json.dumps(audit, indent=2), encoding="utf-8")

    # Save data card
    comp_lines = "\n".join(
        f"| `{c['ticker']}` | `{c['cik']}` | {c['company_name']} | `{c['sic']}` | `{c['companyfacts_bytes']:,}` | `{c['companyfacts_sha256'][:16]}...` |"
        for c in manifest
    )
    card = f"""# FilingLens Data Card — SEC EDGAR XBRL Company Facts

## Source & Policy Compliance
- **Source**: SEC EDGAR Public XBRL API (`{cfg.sec_edgar.docs_url}`)
- **License / Terms**: {cfg.sec_edgar.license} (fetched with declared User-Agent `{cfg.sec_edgar.user_agent}` at `<= 3 req/s`)
- **Ingestion Timestamp (UTC)**: `{audit['ingested_at_utc']}`
- **Universe Size**: `{audit['companies_ingested']}` comparable US software, cloud & semiconductor companies
- **Total 10-K/10-K/A Observations Cached**: `{audit['fact_observations']:,}`
- **Normalized Company-Fiscal-Year Rows**: `{audit['annual_statement_rows']}`
- **Detected Comparative/Restated Facts (`latest != first`)**: `{audit['restatements_detected']}`
- **Anomaly Flags (Fixed Threshold vs Robust MAD-Z)**: `{audit['threshold_anomaly_flags']}` vs `{audit['robust_mad_anomaly_flags']}`

## Company Manifest

| Ticker | CIK | Entity Name | SIC | Facts JSON Bytes | SHA-256 Prefix |
|---|---|---|---|---:|---|
{comp_lines}

## Scope & Advisory Disclaimer
- Educational/analytical decision-support only; **no investment recommendations or return guarantees**.
- Missing XBRL tags remain `NULL`/`UNKNOWN` rather than guessed or zero-imputed.
"""
    card_path = ROOT / "reports" / "data_card.md"
    card_path.parent.mkdir(parents=True, exist_ok=True)
    card_path.write_text(card, encoding="utf-8")
    print(f"FilingLens ingest complete: {audit}")


if __name__ == "__main__":
    main()
