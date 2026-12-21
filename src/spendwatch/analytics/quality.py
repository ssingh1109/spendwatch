"""Automated ingestion data-quality checks."""

from __future__ import annotations

from collections import Counter

from spendwatch.domain.models import DataQualityReport, NormalizedTransaction


class DataQualityValidator:
    """Runs structural and financial sanity checks before warehouse loading."""

    def validate(self, txns: list[NormalizedTransaction]) -> DataQualityReport:
        issues: list[str] = []
        null_merchants = sum(1 for t in txns if not t.merchant or not t.merchant.strip())
        negative_amounts = sum(1 for t in txns if t.amount < 0)
        id_counts = Counter(t.transaction_id for t in txns)
        dup_ids = sum(c - 1 for c in id_counts.values() if c > 1)
        transfers = sum(1 for t in txns if t.is_transfer)
        refunds = sum(1 for t in txns if t.is_refund)
        potential_dups = sum(1 for t in txns if t.is_potential_dup)

        if not txns:
            issues.append("Dataset is empty — no transactions parsed.")
        if null_merchants > 0:
            issues.append(f"{null_merchants} transactions have blank merchant names.")
        if negative_amounts > 0:
            issues.append(f"{negative_amounts} transactions have negative raw amounts.")
        if dup_ids > 0:
            issues.append(f"{dup_ids} duplicate transaction_id values detected.")

        # Warn if transfer debits & credits are materially unbalanced
        xfer_debit = sum(t.amount for t in txns if t.is_transfer and t.direction == "debit")
        xfer_credit = sum(t.amount for t in txns if t.is_transfer and t.direction == "credit")
        if abs(xfer_debit - xfer_credit) > 1.0:
            issues.append(
                f"Internal transfer imbalance detected: debit={xfer_debit:.2f} vs credit={xfer_credit:.2f}"
            )

        return DataQualityReport(
            passed=len(issues) == 0,
            total_rows=len(txns),
            null_merchant_count=null_merchants,
            negative_amount_count=negative_amounts,
            duplicate_id_count=dup_ids,
            transfers_excluded=transfers,
            refunds_matched=refunds,
            potential_duplicates_flagged=potential_dups,
            issues=issues,
        )
