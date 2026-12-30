"""Pydantic schemas for normalized SEC XBRL statements, scenarios, and review notes."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class FactObservation(BaseModel):
    cik: str
    ticker: str
    company_name: str
    metric: str
    xbrl_tag: str
    is_fallback_tag: bool
    fiscal_year: int
    fiscal_period: str
    form: str
    period_start: str | None = None
    period_end: str
    filed_date: str
    accession_number: str
    unit: str
    val: float
    source_url: str


class CompanyYearMetrics(BaseModel):
    cik: str
    ticker: str
    company_name: str
    sic: str = "UNKNOWN"
    sic_description: str = "UNKNOWN"
    fiscal_year: int
    period_end: str
    latest_filed_date: str
    revenue: float | None = None
    gross_profit: float | None = None
    operating_income: float | None = None
    net_income: float | None = None
    total_assets: float | None = None
    total_liabilities: float | None = None
    stockholders_equity: float | None = None
    cash_and_equivalents: float | None = None
    total_debt: float | None = None
    operating_cash_flow: float | None = None
    capex: float | None = None
    free_cash_flow: float | None = None
    gross_margin: float | None = None
    operating_margin: float | None = None
    net_margin: float | None = None
    roe: float | None = None
    roa: float | None = None
    debt_to_equity: float | None = None
    cash_conversion: float | None = None
    fcf_margin: float | None = None
    bs_reconciliation_diff: float | None = None
    bs_reconciliation_rel_err: float | None = None
    cf_reconciliation_diff: float | None = None
    restated_metric_count: int = 0
    anomaly_flag_threshold: bool = False
    anomaly_flag_robust: bool = False
    anomaly_reasons: list[str] = Field(default_factory=list)
    primary_accession: str
    source_url: str


class ScenarioRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=12)
    fiscal_year: int = Field(ge=2015, le=2030)
    revenue_shock_pct: float = Field(default=-10.0, ge=-50.0, le=50.0)
    margin_shock_bps: float = Field(default=-250.0, ge=-2000.0, le=2000.0)
    interest_rate_shock_bps: float = Field(default=200.0, ge=0.0, le=1000.0)


class ReviewNoteRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=12)
    fiscal_year: int | None = None
    accession_number: str | None = Field(default=None, max_length=40)
    category: Literal["restatement_check", "tag_mapping", "margin_driver", "governance"] = "tag_mapping"
    author: str = Field(min_length=1, max_length=80)
    note: str = Field(min_length=2, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=128)
