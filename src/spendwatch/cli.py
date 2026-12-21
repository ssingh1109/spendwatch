"""Unified command-line interface for SpendWatch."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from spendwatch.analytics.leaks import LeakDetector
from spendwatch.analytics.metrics import (
    CategoryVarianceCalculator,
    MonthlyCashFlowCalculator,
    compute_spend_bridge,
)
from spendwatch.config import load_settings
from spendwatch.data.etl import IngestionPipeline
from spendwatch.data.generator import SyntheticStatementGenerator
from spendwatch.logging_config import get_logger
from spendwatch.reporting.brief import GroundedBriefGenerator, build_kpi_context
from spendwatch.reporting.excel_report import ExcelReportExporter
from spendwatch.reporting.html_report import HTMLReportExporter
from spendwatch.warehouse.repository import (
    SQLiteWarehouseRepository,
    SQLServerWarehouseRepository,
    WarehouseRepository,
)

logger = get_logger(__name__)


def _build_repository(backend: str, db_path: Path) -> WarehouseRepository:
    if backend == "sqlserver":
        url = os.getenv("SPENDWATCH_MSSQL_URL")
        if not url:
            raise ValueError("Set SPENDWATCH_MSSQL_URL to use --backend sqlserver")
        return SQLServerWarehouseRepository(url)
    return SQLiteWarehouseRepository(db_path)


def cmd_generate(args: argparse.Namespace) -> None:
    settings = load_settings()
    out_dir = Path(args.output) if args.output else settings.raw_dir
    gen = SyntheticStatementGenerator(year=args.year, seed=args.seed)
    paths = gen.generate(out_dir)
    logger.info("Created %d synthetic files in %s", len(paths), out_dir)


def cmd_ingest(args: argparse.Namespace) -> None:
    settings = load_settings()
    repo = _build_repository(args.backend, settings.db_path)
    pipeline = IngestionPipeline(settings, repo)
    report = pipeline.run(Path(args.raw_dir) if args.raw_dir else None)
    if not report.passed:
        logger.warning("Data quality checks reported issues: %s", report.issues)
        sys.exit(1)


def cmd_report(args: argparse.Namespace) -> None:
    settings = load_settings()
    repo = _build_repository(args.backend, settings.db_path)
    ledger = repo.fetch_net_ledger()
    if ledger.empty:
        raise RuntimeError("Warehouse is empty. Run `spendwatch generate && spendwatch ingest` first.")

    cf = MonthlyCashFlowCalculator().compute(ledger)
    var = CategoryVarianceCalculator().compute(ledger)
    detector = LeakDetector(settings.budgets, settings.rules)
    subs = detector.detect_subscriptions(ledger)
    sub_hist = repo.fetch_subscription_history()

    months = sorted(ledger["year_month"].unique())
    period = args.month or months[-1]
    idx = months.index(period)
    cmp_ym = months[idx - 1] if idx > 0 else None

    bridge = compute_spend_bridge(var, period, cmp_ym) if cmp_ym else var.iloc[0:0]
    leaks = detector.find_all_leaks(ledger, subs, var, latest_month=period)

    kpi_ctx = build_kpi_context(cf, bridge, leaks, period, cmp_ym, settings.budgets.currency_symbol)
    bullets, source = GroundedBriefGenerator(use_llm=not args.no_llm).generate(kpi_ctx)

    out_dir = Path(args.output_dir) if args.output_dir else settings.reports_dir
    cat_cur = var[var["year_month"] == period]
    html_path = HTMLReportExporter().export(
        output_path=out_dir / f"spendwatch_brief_{period}.html",
        period=period,
        kpi_context=kpi_ctx,
        bullets=bullets,
        brief_source=source,
        leaks=leaks,
        category_df=cat_cur,
        subscription_df=sub_hist,
    )
    xlsx_path = ExcelReportExporter().export(
        output_path=out_dir / f"spendwatch_pack_{period}.xlsx",
        period=period,
        bullets=bullets,
        cashflow_df=cf,
        variance_df=var,
        leaks=leaks,
        subscription_df=sub_hist,
    )
    logger.info("HTML brief written to %s", html_path)
    logger.info("Excel pack written to %s", xlsx_path)


def cmd_serve(_: argparse.Namespace) -> None:
    dashboard = Path(__file__).parent / "app" / "dashboard.py"
    subprocess.run([sys.executable, "-m", "panel", "serve", str(dashboard), "--show"], check=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="spendwatch", description="Personal Cash-Flow & Silent Spend-Leak Auditor")
    sub = parser.add_subparsers(dest="command", required=True)

    p_gen = sub.add_parser("generate", help="Generate seeded synthetic multi-account CSV statements")
    p_gen.add_argument("--year", type=int, default=2026)
    p_gen.add_argument("--seed", type=int, default=42)
    p_gen.add_argument("--output", type=str, default=None)
    p_gen.set_defaults(func=cmd_generate)

    p_ing = sub.add_parser("ingest", help="Parse, normalize, validate, and load statements into warehouse")
    p_ing.add_argument("--backend", choices=["sqlite", "sqlserver"], default="sqlite")
    p_ing.add_argument("--raw-dir", type=str, default=None)
    p_ing.set_defaults(func=cmd_ingest)

    p_rep = sub.add_parser("report", help="Export automated HTML brief & multi-tab Excel pack")
    p_rep.add_argument("--backend", choices=["sqlite", "sqlserver"], default="sqlite")
    p_rep.add_argument("--month", type=str, default=None, help="Target YYYY-MM (defaults to latest)")
    p_rep.add_argument("--output-dir", type=str, default=None)
    p_rep.add_argument("--no-llm", action="store_true", help="Force deterministic offline brief")
    p_rep.set_defaults(func=cmd_report)

    p_srv = sub.add_parser("serve", help="Launch interactive HoloViz Panel dashboard")
    p_srv.set_defaults(func=cmd_serve)
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
