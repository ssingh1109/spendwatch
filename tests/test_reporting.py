"""Unit tests for grounded executive brief, HTML report, and Excel pack."""

from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from spendwatch.analytics.leaks import LeakDetector
from spendwatch.analytics.metrics import (
    CategoryVarianceCalculator,
    MonthlyCashFlowCalculator,
    compute_spend_bridge,
)
from spendwatch.config import load_settings
from spendwatch.data.etl import IngestionPipeline
from spendwatch.data.generator import SyntheticStatementGenerator
from spendwatch.reporting.brief import GroundedBriefGenerator, build_kpi_context
from spendwatch.reporting.excel_report import ExcelReportExporter
from spendwatch.reporting.html_report import HTMLReportExporter
from spendwatch.warehouse.repository import SQLiteWarehouseRepository


def test_html_and_excel_report_exports(tmp_path: Path) -> None:
    settings = load_settings()
    raw_dir = tmp_path / "raw"
    repo = SQLiteWarehouseRepository(tmp_path / "test.db")
    SyntheticStatementGenerator(year=2026, seed=42).generate(raw_dir)
    IngestionPipeline(settings, repo).run(raw_dir)

    ledger = repo.fetch_net_ledger()
    cf = MonthlyCashFlowCalculator().compute(ledger)
    var = CategoryVarianceCalculator().compute(ledger)
    bridge = compute_spend_bridge(var, "2026-12", "2026-11")
    detector = LeakDetector(settings.budgets, settings.rules)
    subs = detector.detect_subscriptions(ledger)
    leaks = detector.find_all_leaks(ledger, subs, var, latest_month="2026-12")
    sub_hist = repo.fetch_subscription_history()

    ctx = build_kpi_context(cf, bridge, leaks, "2026-12", "2026-11", "₹")
    bullets, source = GroundedBriefGenerator(use_llm=False).generate(ctx)
    assert source == "deterministic"
    assert len(bullets) >= 3

    html_out = HTMLReportExporter().export(
        output_path=tmp_path / "brief.html",
        period="2026-12",
        kpi_context=ctx,
        bullets=bullets,
        brief_source=source,
        leaks=leaks,
        category_df=var[var["year_month"] == "2026-12"],
        subscription_df=sub_hist,
    )
    assert html_out.exists()
    content = html_out.read_text(encoding="utf-8")
    assert "SpendWatch" in content and "Netflix" in content

    xlsx_out = ExcelReportExporter().export(
        output_path=tmp_path / "pack.xlsx",
        period="2026-12",
        bullets=bullets,
        cashflow_df=cf,
        variance_df=var,
        leaks=leaks,
        subscription_df=sub_hist,
    )
    assert xlsx_out.exists()
    wb = load_workbook(xlsx_out)
    assert {"Executive Summary", "Monthly Cash Flow", "Silent Leaks", "Category Variance", "Subscriptions SCD2"}.issubset(
        set(wb.sheetnames)
    )
