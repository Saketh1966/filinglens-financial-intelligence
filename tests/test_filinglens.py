"""Unit & integration tests for FilingLens XBRL mapping, point-in-time queries, reconciliation & API."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient

from source.filinglens.mart import FilingLensMart
from source.filinglens.schemas import FactObservation
from source.filinglens.xbrl_mapping import parse_company_facts, resolve_point_in_time_facts


def _sample_companyfacts() -> dict:
    return {
        "entityName": "Test Cloud Corp",
        "facts": {
            "us-gaap": {
                "RevenueFromContractWithCustomerExcludingAssessedTax": {
                    "units": {
                        "USD": [
                            {
                                "start": "2024-01-01",
                                "end": "2024-12-31",
                                "val": 1000000000.0,
                                "accn": "0001-25-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2025-02-15",
                            },
                            {
                                "start": "2024-01-01",
                                "end": "2024-12-31",
                                "val": 1050000000.0,
                                "accn": "0001-26-000002",
                                "fy": 2025,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2026-02-20",
                            },
                            # Quarterly duration must be skipped
                            {
                                "start": "2025-01-01",
                                "end": "2025-03-31",
                                "val": 250000000.0,
                                "accn": "0001-25-000010",
                                "fy": 2025,
                                "fp": "Q1",
                                "form": "10-K",
                                "filed": "2025-05-01",
                            },
                        ]
                    }
                },
                "OperatingIncomeLoss": {
                    "units": {
                        "USD": [
                            {
                                "start": "2024-01-01",
                                "end": "2024-12-31",
                                "val": 200000000.0,
                                "accn": "0001-25-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2025-02-15",
                            }
                        ]
                    }
                },
                "Assets": {
                    "units": {
                        "USD": [
                            {
                                "end": "2024-12-31",
                                "val": 800000000.0,
                                "accn": "0001-25-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2025-02-15",
                            }
                        ]
                    }
                },
                "Liabilities": {
                    "units": {
                        "USD": [
                            {
                                "end": "2024-12-31",
                                "val": 300000000.0,
                                "accn": "0001-25-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2025-02-15",
                            }
                        ]
                    }
                },
                "StockholdersEquity": {
                    "units": {
                        "USD": [
                            {
                                "end": "2024-12-31",
                                "val": 500000000.0,
                                "accn": "0001-25-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2025-02-15",
                            }
                        ]
                    }
                },
            }
        },
    }


def test_point_in_time_and_restatement_detection() -> None:
    obs = parse_company_facts(_sample_companyfacts(), ticker="TST", cik="0000000001")
    # 90-day Q1 item filtered out
    assert all(o.period_end != "2025-03-31" for o in obs)

    # Querying as_of 2025-03-01 must see ONLY original 1.0B (no future 2026 leakage)
    pit_2025, _ = resolve_point_in_time_facts(obs, as_of_date="2025-03-01")
    assert pit_2025[("TST", 2024, "revenue")].val == 1_000_000_000.0

    # Querying without cutoff resolves restated 1.05B and logs restatement delta +50M
    latest, restatements = resolve_point_in_time_facts(obs, as_of_date=None)
    assert latest[("TST", 2024, "revenue")].val == 1_050_000_000.0
    assert len(restatements) == 1
    assert restatements[0]["delta"] == 50_000_000.0


def test_mart_reconciliation_notes_scenario_and_excel(tmp_path: Path) -> None:
    db = tmp_path / "fl.duckdb"
    mart = FilingLensMart(db)
    obs: list[FactObservation] = parse_company_facts(_sample_companyfacts(), ticker="TST", cik="0000000001")
    manifest = [
        {
            "ticker": "TST",
            "cik": "0000000001",
            "company_name": "Test Cloud Corp",
            "sic": "7372",
            "sic_description": "Prepackaged Software",
            "companyfacts_sha256": "abc",
        }
    ]
    audit = mart.ingest_observations(manifest=manifest, observations=obs)
    assert audit["restatements_detected"] == 1
    hist = mart.get_company_history("TST")
    assert hist[0]["bs_reconciliation_diff"] == 0.0
    # Missing cash_flow stays None (UNKNOWN)
    assert hist[0]["operating_cash_flow"] is None

    # Idempotent review note
    n1, c1 = mart.add_review_note("TST", 2024, "0001-26-000002", "restatement_check", "QA", "Checked", "id-1")
    n2, c2 = mart.add_review_note("TST", 2024, "0001-26-000002", "restatement_check", "QA", "Checked", "id-1")
    assert c1 is True and c2 is False and n1["note_id"] == n2["note_id"]

    # Scenario & Excel workbook export
    scen = mart.simulate_scenario("TST", 2024, -10.0, -200.0, 100.0)
    assert scen is not None and scen["label"] == "SIMULATED_SCENARIO_ONLY"
    xlsx_bytes = mart.export_excel_bytes("TST")
    assert xlsx_bytes[:2] == b"PK"


def test_real_duckdb_api_endpoints(tmp_path: Path) -> None:
    real_db = Path("artifacts/filinglens.duckdb")
    assert real_db.exists(), "Real SEC EDGAR DuckDB mart must exist"

    # Point test client cleanly at real DuckDB without mutating prod notes by using a temp copy
    import shutil

    temp_db = tmp_path / "copy.duckdb"
    shutil.copy2(real_db, temp_db)
    os.environ["FILINGLENS_DB_PATH"] = str(temp_db)

    from source.filinglens import api as api_mod

    api_mod.state.db_path = temp_db
    api_mod.state.mart = FilingLensMart(temp_db)

    with TestClient(api_mod.app) as client:
        h = client.get("/api/health")
        assert h.status_code == 200 and h.json()["companies_indexed"] == 20
        peers = client.get("/api/peers")
        assert peers.status_code == 200 and peers.json()["count"] == 20
        comp = client.get("/api/company/MSFT")
        assert comp.status_code == 200 and len(comp.json()["history"]) >= 4
        pit = client.get("/api/point-in-time/MSFT/2023?as_of=2023-09-01")
        assert pit.status_code == 200 and all(
            f["filed_date"] <= "2023-09-01" for f in pit.json()["facts"].values()
        )
        xl = client.get("/api/export/excel?ticker=MSFT")
        assert xl.status_code == 200 and xl.content[:2] == b"PK"
