"""Fetch public SEC EDGAR companyfacts & submissions JSON cleanly with declared User-Agent."""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from source.filinglens.config import load_config


def main() -> None:
    cfg = load_config(ROOT / "config" / "default.yaml")
    raw_dir = ROOT / "data" / "raw"
    facts_dir = raw_dir / "companyfacts"
    subs_dir = raw_dir / "submissions"
    facts_dir.mkdir(parents=True, exist_ok=True)
    subs_dir.mkdir(parents=True, exist_ok=True)

    headers = {
        "User-Agent": cfg.sec_edgar.user_agent,
        "Accept-Encoding": "gzip, deflate",
    }

    manifest: list[dict[str, Any]] = []
    with httpx.Client(headers=headers, timeout=30.0) as client:
        tickers_file = raw_dir / "company_tickers.json"
        if not tickers_file.exists():
            resp = client.get(cfg.sec_edgar.tickers_url)
            resp.raise_for_status()
            tickers_file.write_bytes(resp.content)
            time.sleep(cfg.sec_edgar.request_delay_sec)

        tickers_raw = json.loads(tickers_file.read_text(encoding="utf-8"))
        ticker_to_cik: dict[str, dict[str, str]] = {}
        for item in tickers_raw.values():
            tk = str(item.get("ticker", "")).upper()
            cik10 = str(item.get("cik_str", "")).zfill(10)
            ticker_to_cik[tk] = {"cik": cik10, "title": str(item.get("title", tk))}

        for tk in cfg.universe.tickers:
            tk_u = tk.upper()
            if tk_u not in ticker_to_cik:
                print(f"WARN: Ticker {tk_u} not found in SEC company_tickers.json")
                continue
            cik = ticker_to_cik[tk_u]["cik"]

            sub_file = subs_dir / f"CIK{cik}.json"
            if not sub_file.exists():
                url_sub = cfg.sec_edgar.submissions_url_template.format(cik=cik)
                r_sub = client.get(url_sub)
                r_sub.raise_for_status()
                sub_file.write_bytes(r_sub.content)
                time.sleep(cfg.sec_edgar.request_delay_sec)

            fact_file = facts_dir / f"CIK{cik}.json"
            if not fact_file.exists():
                url_fact = cfg.sec_edgar.companyfacts_url_template.format(cik=cik)
                r_fact = client.get(url_fact)
                r_fact.raise_for_status()
                fact_file.write_bytes(r_fact.content)
                time.sleep(cfg.sec_edgar.request_delay_sec)

            sub_meta = json.loads(sub_file.read_text(encoding="utf-8"))
            fact_bytes = fact_file.read_bytes()
            manifest.append(
                {
                    "ticker": tk_u,
                    "cik": cik,
                    "company_name": sub_meta.get("name", ticker_to_cik[tk_u]["title"]),
                    "sic": str(sub_meta.get("sic") or "UNKNOWN"),
                    "sic_description": str(sub_meta.get("sicDescription") or "UNKNOWN"),
                    "companyfacts_bytes": len(fact_bytes),
                    "companyfacts_sha256": hashlib.sha256(fact_bytes).hexdigest(),
                }
            )
            print(f"Cached {tk_u} (CIK {cik}): {len(fact_bytes):,} bytes", flush=True)

    manifest_file = raw_dir / "sec_manifest.json"
    manifest_file.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Saved manifest for {len(manifest)} companies -> {manifest_file}", flush=True)


if __name__ == "__main__":
    main()
