"""FastAPI backend for FilingLens Public Company Financial Intelligence."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import plotly
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from source.filinglens.config import get_project_root, load_config
from source.filinglens.mart import FilingLensMart
from source.filinglens.schemas import ReviewNoteRequest, ScenarioRequest

ROOT = get_project_root()


class AppState:
    def __init__(self) -> None:
        self.root = ROOT
        self.config = load_config()
        db_override = os.getenv("FILINGLENS_DB_PATH")
        self.db_path = Path(db_override) if db_override else (self.root / "artifacts" / "filinglens.duckdb")
        self.mart = FilingLensMart(self.db_path)


state = AppState()

app = FastAPI(
    title="FilingLens — Public Company Financial Intelligence",
    description=(
        "Point-in-time SEC EDGAR XBRL analysis with accounting reconciliation, restatement detection, "
        "and Excel export. Analytical decision-support only; not investment advice."
    ),
    version="0.1.0",
)

frontend_dir = ROOT / "frontend"
if (frontend_dir / "static").exists():
    app.mount("/static", StaticFiles(directory=str(frontend_dir / "static")), name="static")


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    p = frontend_dir / "index.html"
    if not p.exists():
        raise HTTPException(status_code=404, detail="UI missing")
    return HTMLResponse(p.read_text(encoding="utf-8"))


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=204)


@app.get("/assets/plotly.min.js", include_in_schema=False)
def plotly_js() -> FileResponse:
    p = Path(plotly.__file__).resolve().parent / "package_data" / "plotly.min.js"
    if not p.exists():
        raise HTTPException(status_code=404, detail="plotly.min.js not found")
    return FileResponse(p, media_type="application/javascript")


@app.get("/api/health")
def health() -> dict[str, Any]:
    companies = state.mart.list_companies()
    return {
        "status": "ok",
        "companies_indexed": len(companies),
        "license": state.config.sec_edgar.license,
        "disclaimer": (
            "Educational & accounting analysis only; no investment recommendations or return guarantees."
        ),
    }


@app.get("/api/summary")
def summary() -> dict[str, Any]:
    companies = state.mart.list_companies()
    peers = state.mart.get_peer_snapshot()
    restatements = state.mart.get_restatements(limit=500)
    notes = state.mart.list_review_notes()

    audit_path = state.root / "artifacts" / "ingest_audit.json"
    audit = json.loads(audit_path.read_text(encoding="utf-8")) if audit_path.exists() else {}
    bench_path = state.root / "reports" / "benchmark.json"
    benchmark = json.loads(bench_path.read_text(encoding="utf-8")) if bench_path.exists() else {}

    return {
        "companies_count": len(companies),
        "latest_peer_rows": len(peers),
        "restatements_count": len(restatements),
        "review_notes_count": len(notes),
        "audit": audit,
        "benchmark": benchmark,
    }


@app.get("/api/peers")
def peers(fiscal_year: int | None = Query(default=None)) -> dict[str, Any]:
    t0 = time.perf_counter()
    rows = state.mart.get_peer_snapshot(fiscal_year=fiscal_year)
    return {
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "count": len(rows),
        "peers": rows,
    }


@app.get("/api/company/{ticker}")
def company_detail(ticker: str) -> dict[str, Any]:
    history = state.mart.get_company_history(ticker)
    if not history:
        raise HTTPException(status_code=404, detail=f"Ticker '{ticker.upper()}' not found")
    restatements = state.mart.get_restatements(ticker=ticker)
    notes = state.mart.list_review_notes(ticker=ticker)
    return {
        "ticker": ticker.upper(),
        "history": history,
        "restatements": restatements,
        "notes": notes,
    }


@app.get("/api/point-in-time/{ticker}/{fiscal_year}")
def point_in_time(ticker: str, fiscal_year: int, as_of: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$")) -> dict[str, Any]:
    facts = state.mart.query_point_in_time_facts(ticker=ticker, fiscal_year=fiscal_year, as_of_date=as_of)
    return {
        "ticker": ticker.upper(),
        "fiscal_year": fiscal_year,
        "as_of_date": as_of,
        "metrics_count": len(facts),
        "facts": {k: v.model_dump() for k, v in facts.items()},
    }


@app.post("/api/scenario")
def run_scenario(req: ScenarioRequest) -> dict[str, Any]:
    out = state.mart.simulate_scenario(
        ticker=req.ticker,
        fiscal_year=req.fiscal_year,
        revenue_shock_pct=req.revenue_shock_pct,
        margin_shock_bps=req.margin_shock_bps,
        interest_rate_shock_bps=req.interest_rate_shock_bps,
    )
    if out is None:
        raise HTTPException(status_code=404, detail=f"Financials unavailable for {req.ticker} FY{req.fiscal_year}")
    return out


@app.post("/api/notes")
def add_note(req: ReviewNoteRequest) -> dict[str, Any]:
    saved, created = state.mart.add_review_note(
        ticker=req.ticker,
        fiscal_year=req.fiscal_year,
        accession_number=req.accession_number,
        category=req.category,
        author=req.author,
        note=req.note,
        idempotency_key=req.idempotency_key,
    )
    return {"note": saved, "created": created}


@app.get("/api/notes")
def list_notes(ticker: str | None = None) -> dict[str, Any]:
    items = state.mart.list_review_notes(ticker=ticker)
    return {"count": len(items), "notes": items}


@app.get("/api/export/excel")
def export_excel(ticker: str | None = None) -> Response:
    xlsx_bytes = state.mart.export_excel_bytes(ticker=ticker)
    fname = f"FilingLens_{ticker.upper() if ticker else 'Peer_Pack'}.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )
