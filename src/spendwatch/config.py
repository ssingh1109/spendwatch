"""Typed configuration loaders for SpendWatch."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


def find_project_root(start: Path | None = None) -> Path:
    """Locate the SpendWatch repository root by walking up to pyproject.toml."""
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").exists():
            return candidate
    return Path(__file__).resolve().parents[2]


class MerchantRule(BaseModel):
    """Regex rule mapping raw statement strings to a canonical merchant."""

    pattern: str
    canonical: str
    category: str
    is_essential: bool = True


class RulesConfig(BaseModel):
    """Merchant normalization and overlapping-subscription configuration."""

    merchants: list[MerchantRule] = Field(default_factory=list)
    overlapping_subscription_groups: dict[str, list[str]] = Field(default_factory=dict)


class ThresholdsConfig(BaseModel):
    """Detection thresholds for leak and anomaly analytics."""

    late_night_hour_start: int = 21
    duplicate_window_hours: int = 48
    refund_match_window_days: int = 10
    transfer_match_window_days: int = 3
    subscription_min_occurrences: int = 3
    subscription_interval_min_days: int = 24
    subscription_interval_max_days: int = 38
    price_hike_min_pct: float = 5.0
    anomaly_zscore_threshold: float = 1.8


class BudgetsConfig(BaseModel):
    """Monthly category budgets and currency settings."""

    currency: str = "INR"
    currency_symbol: str = "₹"
    monthly_budgets: dict[str, float] = Field(default_factory=dict)
    thresholds: ThresholdsConfig = Field(default_factory=ThresholdsConfig)


class AppSettings(BaseModel):
    """Unified runtime settings for paths, budgets, and normalization rules."""

    root_dir: Path
    raw_dir: Path
    db_path: Path
    reports_dir: Path
    rules: RulesConfig
    budgets: BudgetsConfig


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return data if isinstance(data, dict) else {}


def load_settings(root_dir: Path | None = None) -> AppSettings:
    """Load YAML configs and resolve standard project directories."""
    root = (root_dir or find_project_root()).resolve()
    config_dir = root / "config"
    rules = RulesConfig.model_validate(_load_yaml(config_dir / "rules.yml"))
    budgets = BudgetsConfig.model_validate(_load_yaml(config_dir / "budgets.yml"))
    return AppSettings(
        root_dir=root,
        raw_dir=root / "data" / "raw",
        db_path=root / "data" / "spendwatch.db",
        reports_dir=root / "reports",
        rules=rules,
        budgets=budgets,
    )
