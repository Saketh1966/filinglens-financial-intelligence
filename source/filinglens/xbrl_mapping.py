"""US-GAAP XBRL tag mapping, period normalization, restatement & point-in-time parser."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from source.filinglens.schemas import FactObservation

# Ordered prioritized US-GAAP tags per normalized canonical line item.
# Position 0 is standard preferred tag; indices >= 1 document custom/legacy tag fallbacks.
METRIC_TAG_PRIORITY: dict[str, list[str]] = {
    "revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueServicesNet",
    ],
    "cost_of_revenue": [
        "CostOfRevenue",
        "CostOfGoodsAndServicesSold",
        "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
        "CostOfServices",
    ],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "total_assets": ["Assets"],
    "total_liabilities": ["Liabilities"],
    "liabilities_and_equity": ["LiabilitiesAndStockholdersEquity"],
    "stockholders_equity": [
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ],
    "cash_and_equivalents": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ],
    "long_term_debt": [
        "LongTermDebtNoncurrent",
        "LongTermDebt",
        "LongTermDebtAndCapitalLeaseObligations",
    ],
    "short_term_debt": [
        "LongTermDebtCurrent",
        "DebtCurrent",
        "ShortTermBorrowings",
    ],
    "operating_cash_flow": [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    ],
}

DURATION_METRICS = {
    "revenue",
    "cost_of_revenue",
    "gross_profit",
    "operating_income",
    "net_income",
    "operating_cash_flow",
    "capex",
}

ANNUAL_FORMS = {"10-K", "10-K/A"}


def sec_filing_url(cik: str, accession_number: str) -> str:
    cik_num = str(int(cik))
    acc_nodash = accession_number.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{acc_nodash}/{accession_number}-index.htm"


def _is_full_fiscal_year_duration(start_str: str | None, end_str: str | None) -> bool:
    if not start_str or not end_str:
        return False
    try:
        d0 = date.fromisoformat(start_str[:10])
        d1 = date.fromisoformat(end_str[:10])
        days = (d1 - d0).days
        return 300 <= days <= 385
    except ValueError:
        return False


def _infer_fiscal_year(end_str: str) -> int:
    """Assign nominal calendar/fiscal year from period_end (Jan end dates map to prior calendar year)."""
    d = date.fromisoformat(end_str[:10])
    if d.month == 1:
        return d.year - 1
    return d.year


def parse_company_facts(
    raw_facts: dict[str, Any],
    ticker: str,
    cik: str,
    min_fy: int = 2019,
    max_fy: int = 2026,
) -> list[FactObservation]:
    """Extract all point-in-time USD 10-K/10-K/A observations across canonical XBRL tags."""
    us_gaap = (raw_facts.get("facts") or {}).get("us-gaap") or {}
    company_name = str(raw_facts.get("entityName") or ticker)
    observations: list[FactObservation] = []

    for metric, tag_list in METRIC_TAG_PRIORITY.items():
        is_duration = metric in DURATION_METRICS
        for idx, tag in enumerate(tag_list):
            concept = us_gaap.get(tag)
            if not concept:
                continue
            units = (concept.get("units") or {}).get("USD") or []
            for item in units:
                form = str(item.get("form") or "")
                if form not in ANNUAL_FORMS:
                    continue
                end_str = item.get("end")
                filed_str = item.get("filed")
                accn = item.get("accn")
                val = item.get("val")
                if not end_str or not filed_str or not accn or val is None:
                    continue
                start_str = item.get("start")
                if is_duration and not _is_full_fiscal_year_duration(start_str, end_str):
                    continue
                if not is_duration and item.get("frame", "") and "Q" in str(item.get("frame", "")):
                    # Skip purely quarterly instant tags if explicitly labeled Q1-Q3
                    fp_raw = str(item.get("fp") or "")
                    if fp_raw in {"Q1", "Q2", "Q3"}:
                        continue
                fp = str(item.get("fp") or "FY")
                if is_duration and fp not in {"FY", ""}:
                    # Only include full-year statements from 10-K
                    if fp != "FY":
                        continue
                fy = _infer_fiscal_year(end_str)
                if fy < min_fy or fy > max_fy:
                    continue

                observations.append(
                    FactObservation(
                        cik=cik,
                        ticker=ticker,
                        company_name=company_name,
                        metric=metric,
                        xbrl_tag=tag,
                        is_fallback_tag=idx > 0,
                        fiscal_year=fy,
                        fiscal_period="FY",
                        form=form,
                        period_start=start_str[:10] if start_str else None,
                        period_end=end_str[:10],
                        filed_date=filed_str[:10],
                        accession_number=str(accn),
                        unit="USD",
                        val=float(val),
                        source_url=sec_filing_url(cik, str(accn)),
                    )
                )
    return observations


def resolve_point_in_time_facts(
    observations: list[FactObservation],
    as_of_date: str | None = None,
) -> tuple[dict[tuple[str, int, str], FactObservation], list[dict[str, Any]]]:
    """Select canonical fact per (ticker, fy, metric) observable <= as_of_date, tracking restatements."""
    # Group candidate entries per (ticker, fy, metric, xbrl_tag)
    grouped: dict[tuple[str, int, str], list[FactObservation]] = defaultdict(list)
    for obs in observations:
        if as_of_date and obs.filed_date > as_of_date:
            continue
        grouped[(obs.ticker, obs.fiscal_year, obs.metric)].append(obs)

    resolved: dict[tuple[str, int, str], FactObservation] = {}
    restatements: list[dict[str, Any]] = []

    for key, entries in grouped.items():
        ticker, fy, metric = key
        # Respect canonical XBRL tag precedence (lowest index in METRIC_TAG_PRIORITY)
        priority_list = METRIC_TAG_PRIORITY[metric]
        present_tags = {e.xbrl_tag for e in entries}
        chosen_tag = next((t for t in priority_list if t in present_tags), entries[0].xbrl_tag)
        tag_entries = [e for e in entries if e.xbrl_tag == chosen_tag]

        # Sort chronologically by filed_date, then accession
        tag_entries.sort(key=lambda e: (e.filed_date, e.accession_number))

        # Keep latest distinct period_end for that fiscal year (handles 52/53-week shifts cleanly)
        latest = tag_entries[-1]
        same_end_entries = [e for e in tag_entries if e.period_end == latest.period_end]
        same_end_entries.sort(key=lambda e: (e.filed_date, e.accession_number))
        first_obs = same_end_entries[0]
        latest_obs = same_end_entries[-1]

        resolved[key] = latest_obs

        if len(same_end_entries) >= 2:
            tol = max(1.0, 1e-4 * abs(first_obs.val))
            if abs(latest_obs.val - first_obs.val) > tol:
                restatements.append(
                    {
                        "ticker": ticker,
                        "fiscal_year": fy,
                        "metric": metric,
                        "xbrl_tag": chosen_tag,
                        "period_end": latest_obs.period_end,
                        "first_filed_date": first_obs.filed_date,
                        "first_accession": first_obs.accession_number,
                        "first_val": first_obs.val,
                        "latest_filed_date": latest_obs.filed_date,
                        "latest_accession": latest_obs.accession_number,
                        "latest_val": latest_obs.val,
                        "delta": latest_obs.val - first_obs.val,
                    }
                )

    return resolved, restatements
