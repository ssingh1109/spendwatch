"""Integration tests for synthetic ETL, SQLite star schema, SCD2, analytics, and leak detection."""

from __future__ import annotations

from pathlib import Path

from spendwatch.analytics.leaks import LeakDetector
from spendwatch.analytics.metrics import (
    CashFlowWaterfallCalculator,
    CategoryVarianceCalculator,
    MonthlyCashFlowCalculator,
    compute_spend_bridge,
)
from spendwatch.analytics.simulator import SavingsSimulator
from spendwatch.config import load_settings
from spendwatch.data.etl import IngestionPipeline
from spendwatch.data.generator import SyntheticStatementGenerator
from spendwatch.warehouse.repository import SQLiteWarehouseRepository


def test_end_to_end_pipeline_and_scd2_price_hikes(tmp_path: Path) -> None:
    settings = load_settings()
    raw_dir = tmp_path / "raw"
    db_path = tmp_path / "test_spendwatch.db"

    SyntheticStatementGenerator(year=2026, seed=42).generate(raw_dir)
    repo = SQLiteWarehouseRepository(db_path)
    dq = IngestionPipeline(settings, repo).run(raw_dir)

    assert dq.passed is True
    assert dq.transfers_excluded >= 40
    assert dq.refunds_matched >= 4
    assert dq.potential_duplicates_flagged >= 2

    # Idempotency check: running ingestion twice must not duplicate rows
    ledger_first = repo.fetch_net_ledger()
    IngestionPipeline(settings, repo).run(raw_dir)
    ledger_second = repo.fetch_net_ledger()
    assert len(ledger_first) == len(ledger_second)

    # SCD Type 2 verification for silent Netflix hike (499 -> 649)
    sub_hist = repo.fetch_subscription_history()
    netflix = sub_hist[sub_hist["merchant"] == "Netflix"].sort_values("effective_from")
    assert len(netflix) == 2
    assert float(netflix.iloc[0]["billing_amount"]) == 499.0
    assert bool(netflix.iloc[0]["is_current"]) is False
    assert float(netflix.iloc[1]["billing_amount"]) == 649.0
    assert bool(netflix.iloc[1]["is_current"]) is True

    # Cash-flow, waterfall & variance calculations
    cf = MonthlyCashFlowCalculator().compute(ledger_first)
    var = CategoryVarianceCalculator().compute(ledger_first)
    wf = CashFlowWaterfallCalculator().compute(ledger_first, "2026-12")
    bridge = compute_spend_bridge(var, "2026-12", "2026-11")
    assert len(cf) == 12
    assert not wf.empty
    assert wf.iloc[-1]["step"] == "Free Cash"
    assert not bridge.empty

    # Leak detector should catch price hikes, overlaps, duplicates, and late-night creep
    detector = LeakDetector(settings.budgets, settings.rules)
    subs = detector.detect_subscriptions(ledger_first)
    leaks = detector.find_all_leaks(ledger_first, subs, var, latest_month="2026-12")
    leak_types = {lk.leak_type for lk in leaks}
    assert "price_hike" in leak_types
    assert "overlapping_subscription" in leak_types
    assert "duplicate_charge" in leak_types
    assert "late_night_creep" in leak_types


def test_savings_simulator_compounding() -> None:
    res = SavingsSimulator().simulate(
        avg_food_delivery=5000,
        avg_dining=3000,
        avg_shopping=4000,
        food_cut_pct=30,
        dining_cut_pct=20,
        shopping_cut_pct=10,
        cancelled_subs_monthly=500,
        annual_return_pct=10.0,
    )
    assert res.total_monthly_savings == 3000.0
    assert res.annual_savings == 36000.0
    assert res.projected_5yr_value > 180000.0
