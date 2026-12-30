"""Typed YAML configuration loader for FilingLens."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel


class SecEdgarConfig(BaseModel):
    docs_url: str
    tickers_url: str
    companyfacts_url_template: str
    submissions_url_template: str
    user_agent: str
    request_delay_sec: float = 0.35
    license: str


class UniverseConfig(BaseModel):
    sector: str
    min_fy: int = 2019
    max_fy: int = 2026
    tickers: list[str]


class AnomalyConfig(BaseModel):
    mad_z_threshold: float = 3.0
    fixed_op_margin_floor: float = 0.0
    fixed_leverage_ceiling: float = 3.0


class FilingLensConfig(BaseModel):
    seed: int = 42
    sec_edgar: SecEdgarConfig
    universe: UniverseConfig
    anomaly: AnomalyConfig


def get_project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def load_config(config_path: str | Path | None = None) -> FilingLensConfig:
    root = get_project_root()
    path = Path(config_path or os.getenv("FILINGLENS_CONFIG_PATH") or (root / "config" / "default.yaml"))
    if not path.is_absolute():
        path = root / path
    with path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return FilingLensConfig.model_validate(raw)
