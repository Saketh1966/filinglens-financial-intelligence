"""DuckDB analytical mart, statement normalization, peer benchmarking, anomalies & Excel export."""

from __future__ import annotations

import io
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import xlsxwriter

from source.filinglens.schemas import CompanyYearMetrics, FactObservation
from source.filinglens.xbrl_mapping import resolve_point_in_time_facts


def _safe_div(num: float | None, den: float | None) -> float | None:
    if num is None or den is None or abs(den) < 1e-6:
        return None
    return num / den


class FilingLensMart:
    """Thread-safe DuckDB mart for point-in-time SEC EDGAR financials & review workflow."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> duckdb.DuckDBPyConnection:
        return duckdb.connect(str(self.db_path))

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS companies (
                    ticker VARCHAR PRIMARY KEY,
                    cik VARCHAR NOT NULL,
                    company_name VARCHAR NOT NULL,
                    sic VARCHAR NOT NULL,
                    sic_description VARCHAR NOT NULL,
                    companyfacts_sha256 VARCHAR NOT NULL
                );
                CREATE TABLE IF NOT EXISTS fact_observations (
                    cik VARCHAR,
                    ticker VARCHAR,
                    company_name VARCHAR,
                    metric VARCHAR,
                    xbrl_tag VARCHAR,
                    is_fallback_tag BOOLEAN,
                    fiscal_year INTEGER,
                    fiscal_period VARCHAR,
                    form VARCHAR,
                    period_start VARCHAR,
                    period_end VARCHAR,
                    filed_date VARCHAR,
                    accession_number VARCHAR,
                    unit VARCHAR,
                    val DOUBLE,
                    source_url VARCHAR
                );
                CREATE TABLE IF NOT EXISTS annual_financials (
                    cik VARCHAR,
                    ticker VARCHAR,
                    company_name VARCHAR,
                    sic VARCHAR,
                    sic_description VARCHAR,
                    fiscal_year INTEGER,
                    period_end VARCHAR,
                    latest_filed_date VARCHAR,
                    revenue DOUBLE,
                    gross_profit DOUBLE,
                    operating_income DOUBLE,
                    net_income DOUBLE,
                    total_assets DOUBLE,
                    total_liabilities DOUBLE,
                    stockholders_equity DOUBLE,
                    cash_and_equivalents DOUBLE,
                    total_debt DOUBLE,
                    operating_cash_flow DOUBLE,
                    capex DOUBLE,
                    free_cash_flow DOUBLE,
                    gross_margin DOUBLE,
                    operating_margin DOUBLE,
                    net_margin DOUBLE,
                    roe DOUBLE,
                    roa DOUBLE,
                    debt_to_equity DOUBLE,
                    cash_conversion DOUBLE,
                    fcf_margin DOUBLE,
                    bs_reconciliation_diff DOUBLE,
                    bs_reconciliation_rel_err DOUBLE,
                    cf_reconciliation_diff DOUBLE,
                    restated_metric_count INTEGER,
                    anomaly_flag_threshold BOOLEAN,
                    anomaly_flag_robust BOOLEAN,
                    anomaly_reasons_json VARCHAR,
                    primary_accession VARCHAR,
                    source_url VARCHAR,
                    PRIMARY KEY (ticker, fiscal_year)
                );
                CREATE TABLE IF NOT EXISTS restatement_events (
                    ticker VARCHAR,
                    fiscal_year INTEGER,
                    metric VARCHAR,
                    xbrl_tag VARCHAR,
                    period_end VARCHAR,
                    first_filed_date VARCHAR,
                    first_accession VARCHAR,
                    first_val DOUBLE,
                    latest_filed_date VARCHAR,
                    latest_accession VARCHAR,
                    latest_val DOUBLE,
                    delta DOUBLE
                );
                CREATE TABLE IF NOT EXISTS review_notes (
                    note_id VARCHAR PRIMARY KEY,
                    idempotency_key VARCHAR,
                    ticker VARCHAR NOT NULL,
                    fiscal_year INTEGER,
                    accession_number VARCHAR,
                    category VARCHAR NOT NULL,
                    author VARCHAR NOT NULL,
                    note VARCHAR NOT NULL,
                    created_at VARCHAR NOT NULL
                );
                """
            )

    def ingest_observations(
        self,
        manifest: list[dict[str, Any]],
        observations: list[FactObservation],
        mad_z_threshold: float = 3.0,
        fixed_op_margin_floor: float = 0.0,
        fixed_leverage_ceiling: float = 3.0,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute("DELETE FROM companies")
            conn.execute("DELETE FROM fact_observations")
            conn.execute("DELETE FROM annual_financials")
            conn.execute("DELETE FROM restatement_events")

            comp_df = pd.DataFrame(manifest)[
                ["ticker", "cik", "company_name", "sic", "sic_description", "companyfacts_sha256"]
            ]
            conn.register("comp_df", comp_df)
            conn.execute("INSERT INTO companies SELECT * FROM comp_df")

            obs_df = pd.DataFrame([o.model_dump() for o in observations])
            obs_cols = ", ".join(obs_df.columns)
            conn.register("obs_df", obs_df)
            conn.execute(f"INSERT INTO fact_observations ({obs_cols}) SELECT {obs_cols} FROM obs_df")

            resolved, restatements = resolve_point_in_time_facts(observations, as_of_date=None)
            if restatements:
                rest_df = pd.DataFrame(restatements)
                conn.register("rest_df", rest_df)
                conn.execute("INSERT INTO restatement_events SELECT * FROM rest_df")

            rest_counts: dict[tuple[str, int], int] = {}
            for r in restatements:
                k = (r["ticker"], int(r["fiscal_year"]))
                rest_counts[k] = rest_counts.get(k, 0) + 1

            meta_by_ticker = {m["ticker"]: m for m in manifest}
            years_by_ticker = sorted({(tk, fy) for (tk, fy, _) in resolved})

            rows: list[CompanyYearMetrics] = []
            for tk, fy in years_by_ticker:
                meta = meta_by_ticker.get(tk)
                if not meta:
                    continue

                def get_obs(m: str) -> FactObservation | None:
                    return resolved.get((tk, fy, m))

                def get_val(m: str) -> float | None:
                    o = get_obs(m)
                    return o.val if o else None

                rev = get_val("revenue")
                cost = get_val("cost_of_revenue")
                gp = get_val("gross_profit")
                if gp is None and rev is not None and cost is not None:
                    gp = rev - cost
                opinc = get_val("operating_income")
                ni = get_val("net_income")
                assets = get_val("total_assets")
                liab = get_val("total_liabilities")
                liab_eq = get_val("liabilities_and_equity")
                eq = get_val("stockholders_equity")
                cash = get_val("cash_and_equivalents")
                ltd = get_val("long_term_debt")
                std = get_val("short_term_debt")
                debt = (ltd or 0.0) + (std or 0.0) if (ltd is not None or std is not None) else None
                ocf = get_val("operating_cash_flow")
                capex = get_val("capex")
                fcf = (ocf - capex) if (ocf is not None and capex is not None) else None

                # Balance-sheet accounting reconciliation:
                # Prefer direct Assets - (Liabilities + Equity); if Liab missing directly, check Assets - LiabilitiesAndStockholdersEquity
                bs_diff: float | None = None
                bs_rel_err: float | None = None
                if assets is not None and liab is not None and eq is not None:
                    bs_diff = assets - (liab + eq)
                    bs_rel_err = abs(bs_diff) / max(abs(assets), 1.0)
                elif assets is not None and liab_eq is not None:
                    bs_diff = assets - liab_eq
                    bs_rel_err = abs(bs_diff) / max(abs(assets), 1.0)
                    if liab is None and eq is not None:
                        liab = liab_eq - eq

                cf_diff: float | None = None
                if fcf is not None and ocf is not None and capex is not None:
                    cf_diff = fcf - (ocf - capex)

                # Choose primary accession from revenue/assets/net_income observation
                anchor = get_obs("revenue") or get_obs("total_assets") or get_obs("net_income")
                if not anchor:
                    continue

                d2e = _safe_div(debt, eq) if (debt is not None and eq is not None and eq > 0) else None
                rows.append(
                    CompanyYearMetrics(
                        cik=meta["cik"],
                        ticker=tk,
                        company_name=meta["company_name"],
                        sic=meta["sic"],
                        sic_description=meta["sic_description"],
                        fiscal_year=fy,
                        period_end=anchor.period_end,
                        latest_filed_date=anchor.filed_date,
                        revenue=rev,
                        gross_profit=gp,
                        operating_income=opinc,
                        net_income=ni,
                        total_assets=assets,
                        total_liabilities=liab,
                        stockholders_equity=eq,
                        cash_and_equivalents=cash,
                        total_debt=debt,
                        operating_cash_flow=ocf,
                        capex=capex,
                        free_cash_flow=fcf,
                        gross_margin=_safe_div(gp, rev),
                        operating_margin=_safe_div(opinc, rev),
                        net_margin=_safe_div(ni, rev),
                        roe=_safe_div(ni, eq) if (eq is not None and eq > 0) else None,
                        roa=_safe_div(ni, assets) if (assets is not None and assets > 0) else None,
                        debt_to_equity=d2e,
                        cash_conversion=_safe_div(ocf, ni) if (ni is not None and abs(ni) > 1e-6) else None,
                        fcf_margin=_safe_div(fcf, rev),
                        bs_reconciliation_diff=bs_diff,
                        bs_reconciliation_rel_err=bs_rel_err,
                        cf_reconciliation_diff=cf_diff,
                        restated_metric_count=rest_counts.get((tk, fy), 0),
                        primary_accession=anchor.accession_number,
                        source_url=anchor.source_url,
                    )
                )

            # Compare fixed threshold anomaly baseline vs cross-sectional robust MAD-Z detector
            op_margins = [r.operating_margin for r in rows if r.operating_margin is not None]
            cash_convs = [r.cash_conversion for r in rows if r.cash_conversion is not None]

            def _mad_stats(vals: list[float]) -> tuple[float, float]:
                if len(vals) < 5:
                    return 0.0, 1.0
                med = float(np.median(vals))
                mad = float(np.median(np.abs(np.array(vals) - med))) * 1.4826
                return med, max(mad, 1e-6)

            om_med, om_mad = _mad_stats(op_margins)
            cc_med, cc_mad = _mad_stats(cash_convs)

            for r in rows:
                reasons: list[str] = []
                thr_flag = False
                if r.operating_margin is not None and r.operating_margin < fixed_op_margin_floor:
                    thr_flag = True
                    reasons.append(f"Threshold: operating_margin={r.operating_margin:.2%} < {fixed_op_margin_floor:.1%}")
                if r.debt_to_equity is not None and r.debt_to_equity > fixed_leverage_ceiling:
                    thr_flag = True
                    reasons.append(f"Threshold: debt_to_equity={r.debt_to_equity:.2f} > {fixed_leverage_ceiling:.1f}")
                r.anomaly_flag_threshold = thr_flag

                mad_flag = False
                if r.operating_margin is not None:
                    z_om = (r.operating_margin - om_med) / om_mad
                    if z_om < -mad_z_threshold:
                        mad_flag = True
                        reasons.append(f"Robust MAD-Z: operating_margin z={z_om:.2f} (< -{mad_z_threshold})")
                if r.cash_conversion is not None:
                    z_cc = abs(r.cash_conversion - cc_med) / cc_mad
                    if z_cc > mad_z_threshold:
                        mad_flag = True
                        reasons.append(f"Robust MAD-Z: cash_conversion |z|={z_cc:.2f} (> {mad_z_threshold})")
                r.anomaly_flag_robust = mad_flag
                r.anomaly_reasons = reasons

            records = []
            for r in rows:
                d = r.model_dump()
                d["anomaly_reasons_json"] = json.dumps(d.pop("anomaly_reasons"))
                records.append(d)
            ann_df = pd.DataFrame(records)
            cols_sql = ", ".join(ann_df.columns)
            conn.register("ann_df", ann_df)
            conn.execute(f"INSERT INTO annual_financials ({cols_sql}) SELECT {cols_sql} FROM ann_df")

        return {
            "companies_ingested": len(manifest),
            "fact_observations": len(observations),
            "annual_statement_rows": len(rows),
            "restatements_detected": len(restatements),
            "threshold_anomaly_flags": sum(1 for r in rows if r.anomaly_flag_threshold),
            "robust_mad_anomaly_flags": sum(1 for r in rows if r.anomaly_flag_robust),
        }

    def query_point_in_time_facts(self, ticker: str, fiscal_year: int, as_of_date: str) -> dict[str, FactObservation]:
        """Query DuckDB directly for only XBRL facts filed on or before as_of_date."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM fact_observations
                WHERE ticker = ? AND fiscal_year = ? AND filed_date <= ?
                """,
                [ticker.upper(), fiscal_year, as_of_date],
            ).fetchdf()
        if rows.empty:
            return {}
        obs = [FactObservation(**rec) for rec in _clean_df_records(rows)]
        resolved, _ = resolve_point_in_time_facts(obs, as_of_date=as_of_date)
        return {metric: val for (_, _, metric), val in resolved.items()}

    def list_companies(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return conn.execute("SELECT * FROM companies ORDER BY ticker").fetchdf().to_dict(orient="records")

    def get_peer_snapshot(self, fiscal_year: int | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if fiscal_year is None:
                df = conn.execute(
                    """
                    WITH latest AS (
                        SELECT ticker, MAX(fiscal_year) AS max_fy
                        FROM annual_financials
                        WHERE revenue IS NOT NULL
                        GROUP BY ticker
                    )
                    SELECT a.* FROM annual_financials a
                    JOIN latest l ON a.ticker = l.ticker AND a.fiscal_year = l.max_fy
                    ORDER BY a.revenue DESC NULLS LAST
                    """
                ).fetchdf()
            else:
                df = conn.execute(
                    "SELECT * FROM annual_financials WHERE fiscal_year = ? ORDER BY revenue DESC NULLS LAST",
                    [fiscal_year],
                ).fetchdf()
        return _clean_df_records(df)

    def get_company_history(self, ticker: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            df = conn.execute(
                "SELECT * FROM annual_financials WHERE ticker = ? ORDER BY fiscal_year DESC",
                [ticker.upper()],
            ).fetchdf()
        return _clean_df_records(df)

    def get_restatements(self, ticker: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if ticker:
                df = conn.execute(
                    "SELECT * FROM restatement_events WHERE ticker = ? ORDER BY ABS(delta) DESC LIMIT ?",
                    [ticker.upper(), limit],
                ).fetchdf()
            else:
                df = conn.execute(
                    "SELECT * FROM restatement_events ORDER BY ABS(delta) DESC LIMIT ?",
                    [limit],
                ).fetchdf()
        return _clean_df_records(df)

    def add_review_note(
        self,
        ticker: str,
        fiscal_year: int | None,
        accession_number: str | None,
        category: str,
        author: str,
        note: str,
        idempotency_key: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        with self._connect() as conn:
            if idempotency_key:
                existing = conn.execute(
                    "SELECT * FROM review_notes WHERE idempotency_key = ?", [idempotency_key]
                ).fetchdf()
                if not existing.empty:
                    return _clean_df_records(existing)[0], False
            nid = f"note-{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO review_notes (note_id, idempotency_key, ticker, fiscal_year, accession_number, category, author, note, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [nid, idempotency_key, ticker.upper(), fiscal_year, accession_number, category, author, note, now],
            )
            saved = conn.execute("SELECT * FROM review_notes WHERE note_id = ?", [nid]).fetchdf()
        return _clean_df_records(saved)[0], True

    def list_review_notes(self, ticker: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if ticker:
                df = conn.execute(
                    "SELECT * FROM review_notes WHERE ticker = ? ORDER BY created_at DESC",
                    [ticker.upper()],
                ).fetchdf()
            else:
                df = conn.execute("SELECT * FROM review_notes ORDER BY created_at DESC").fetchdf()
        return _clean_df_records(df)

    def simulate_scenario(
        self,
        ticker: str,
        fiscal_year: int,
        revenue_shock_pct: float,
        margin_shock_bps: float,
        interest_rate_shock_bps: float,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            df = conn.execute(
                "SELECT * FROM annual_financials WHERE ticker = ? AND fiscal_year = ?",
                [ticker.upper(), fiscal_year],
            ).fetchdf()
        if df.empty:
            return None
        row = _clean_df_records(df)[0]
        rev = row.get("revenue")
        op_m = row.get("operating_margin")
        debt = row.get("total_debt") or 0.0
        ni = row.get("net_income")
        if rev is None or op_m is None:
            return None

        stressed_rev = rev * (1.0 + revenue_shock_pct / 100.0)
        stressed_op_margin = op_m + (margin_shock_bps / 10_000.0)
        stressed_ebit = stressed_rev * stressed_op_margin
        extra_interest = debt * (interest_rate_shock_bps / 10_000.0)
        stressed_ebt_proxy = (ni if ni is not None else stressed_ebit) + (stressed_ebit - (row.get("operating_income") or 0.0)) - extra_interest

        return {
            "label": "SIMULATED_SCENARIO_ONLY",
            "disclaimer": "Deterministic pro-forma sensitivity only; not investment advice or forecast.",
            "ticker": ticker.upper(),
            "fiscal_year": fiscal_year,
            "baseline_revenue_usd": rev,
            "stressed_revenue_usd": round(stressed_rev, 2),
            "baseline_operating_margin": round(op_m, 4),
            "stressed_operating_margin": round(stressed_op_margin, 4),
            "baseline_operating_income_usd": row.get("operating_income"),
            "stressed_operating_income_usd": round(stressed_ebit, 2),
            "incremental_debt_service_usd": round(extra_interest, 2),
            "stressed_net_income_proxy_usd": round(stressed_ebt_proxy, 2),
            "primary_accession": row.get("primary_accession"),
            "source_url": row.get("source_url"),
        }

    def export_excel_bytes(self, ticker: str | None = None) -> bytes:
        peers = pd.DataFrame(self.get_peer_snapshot(fiscal_year=None))
        history = pd.DataFrame(self.get_company_history(ticker) if ticker else self.get_peer_snapshot(fiscal_year=None))
        restatements = pd.DataFrame(self.get_restatements(ticker=ticker, limit=200))

        with self._connect() as conn:
            tags_df = conn.execute(
                """
                SELECT metric, xbrl_tag, is_fallback_tag, COUNT(*) AS observation_count
                FROM fact_observations
                GROUP BY metric, xbrl_tag, is_fallback_tag
                ORDER BY metric, is_fallback_tag, observation_count DESC
                """
            ).fetchdf()

        buf = io.BytesIO()
        wb = xlsxwriter.Workbook(buf, {"in_memory": True, "nan_inf_to_errors": True})
        hdr_fmt = wb.add_format({"bold": True, "bg_color": "#0F172A", "font_color": "#FFFFFF"})

        for sheet_name, df in [
            ("Peer_Comparison", peers),
            ("Annual_Statements", history),
            ("Restatements_Audit", restatements),
            ("XBRL_Tag_Lineage", tags_df),
        ]:
            ws = wb.add_worksheet(sheet_name)
            if df.empty:
                ws.write(0, 0, "No records matching selection", hdr_fmt)
                continue
            for col_i, col_name in enumerate(df.columns):
                ws.write(0, col_i, str(col_name), hdr_fmt)
            for row_i, vals in enumerate(df.itertuples(index=False), start=1):
                for col_i, val in enumerate(vals):
                    if isinstance(val, list):
                        ws.write(row_i, col_i, "; ".join(str(x) for x in val))
                    elif isinstance(val, float) and (np.isnan(val) or np.isinf(val)):
                        ws.write(row_i, col_i, "UNKNOWN")
                    else:
                        ws.write(row_i, col_i, val)
        wb.close()
        return buf.getvalue()


def _clean_df_records(df: pd.DataFrame) -> list[dict[str, Any]]:
    records = df.to_dict(orient="records")
    cleaned: list[dict[str, Any]] = []
    for rec in records:
        out: dict[str, Any] = {}
        for k, v in rec.items():
            if isinstance(v, float) and (np.isnan(v) or np.isinf(v)):
                out[k] = None
            elif k == "anomaly_reasons_json" and isinstance(v, str):
                out["anomaly_reasons"] = json.loads(v)
            else:
                out[k] = v
        cleaned.append(out)
    return cleaned
