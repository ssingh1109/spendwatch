"""End-to-end ETL orchestrator: parse -> normalize -> DQ check -> load warehouse -> SCD2 update."""

from __future__ import annotations

from pathlib import Path

from spendwatch.analytics.leaks import LeakDetector
from spendwatch.analytics.quality import DataQualityValidator
from spendwatch.config import AppSettings
from spendwatch.data.generator import ACCOUNTS
from spendwatch.data.normalizer import MerchantNormalizer
from spendwatch.data.parsers import StatementParserFactory
from spendwatch.domain.models import DataQualityReport
from spendwatch.logging_config import get_logger
from spendwatch.warehouse.repository import WarehouseRepository

logger = get_logger(__name__)


class IngestionPipeline:
    """Coordinates ingestion of all CSV statements in raw_dir into a WarehouseRepository."""

    def __init__(self, settings: AppSettings, repository: WarehouseRepository) -> None:
        self.settings = settings
        self.repository = repository
        self.normalizer = MerchantNormalizer(settings.rules, settings.budgets.thresholds)
        self.validator = DataQualityValidator()
        self.leak_detector = LeakDetector(settings.budgets, settings.rules)

    def run(self, raw_dir: Path | None = None) -> DataQualityReport:
        """Execute full idempotent warehouse load and return the DataQualityReport."""
        target_dir = raw_dir or self.settings.raw_dir
        csv_files = sorted(target_dir.glob("*.csv"))
        if not csv_files:
            raise FileNotFoundError(f"No CSV statement files found in {target_dir}")

        raw_txns = []
        for path in csv_files:
            parser = StatementParserFactory.for_file(path)
            parsed = parser.parse_file(path)
            logger.info("Parsed %d rows from %s via %s", len(parsed), path.name, parser.__class__.__name__)
            raw_txns.extend(parsed)

        normalized = self.normalizer.normalize(raw_txns)
        dq_report = self.validator.validate(normalized)

        self.repository.initialize_schema()
        self.repository.upsert_accounts(ACCOUNTS)
        self.repository.upsert_categories(self.settings.budgets.monthly_budgets, normalized)
        self.repository.load_transactions(normalized)

        # Detect recurring subscriptions and persist SCD Type 2 version history
        ledger_df = self.repository.fetch_net_ledger()
        subscriptions = self.leak_detector.detect_subscriptions(ledger_df)
        self.repository.sync_subscriptions_scd2(subscriptions)

        self.repository.record_audit(dq_report, notes=f"Loaded {len(csv_files)} files from {target_dir.name}")
        logger.info(
            "ETL complete | rows=%d | transfers_excluded=%d | refunds=%d | dups=%d | dq=%s",
            dq_report.total_rows,
            dq_report.transfers_excluded,
            dq_report.refunds_matched,
            dq_report.potential_duplicates_flagged,
            "PASS" if dq_report.passed else "FAIL",
        )
        return dq_report
