"""Merchant normalization, category assignment, transfer pairing, and refund matching."""

from __future__ import annotations

import re
from datetime import timedelta

from spendwatch.config import RulesConfig, ThresholdsConfig
from spendwatch.domain.models import NormalizedTransaction, RawTransaction


class MerchantNormalizer:
    """Cleans raw bank narrations into canonical merchant names and categories."""

    def __init__(self, rules: RulesConfig, thresholds: ThresholdsConfig) -> None:
        self._compiled = [
            (re.compile(rule.pattern, re.IGNORECASE), rule) for rule in rules.merchants
        ]
        self._thresholds = thresholds

    def classify(self, description: str) -> tuple[str, str, bool]:
        """Return (canonical_merchant, category, is_essential)."""
        for regex, rule in self._compiled:
            if regex.search(description):
                return rule.canonical, rule.category, rule.is_essential
        cleaned = re.sub(r"[^A-Za-z0-9 ]+", " ", description).strip()
        fallback = " ".join(cleaned.split()[:3]).title() or "Unknown Merchant"
        return fallback, "Other", False

    def normalize(self, raw_txns: list[RawTransaction]) -> list[NormalizedTransaction]:
        """Transform raw transactions and annotate transfers, refunds, and duplicates."""
        normalized: list[NormalizedTransaction] = []
        for raw in sorted(raw_txns, key=lambda r: (r.txn_timestamp, r.transaction_id)):
            merchant, category, is_essential = self.classify(raw.raw_description)
            signed = raw.amount if raw.direction == "credit" else -raw.amount
            is_transfer = category == "Transfer"
            is_late_night = raw.txn_timestamp.hour >= self._thresholds.late_night_hour_start
            is_weekend = raw.txn_timestamp.weekday() >= 5
            normalized.append(
                NormalizedTransaction(
                    transaction_id=raw.transaction_id,
                    account_code=raw.account_code,
                    txn_timestamp=raw.txn_timestamp,
                    txn_date=raw.txn_timestamp.date(),
                    txn_hour=raw.txn_timestamp.hour,
                    raw_description=raw.raw_description,
                    merchant=merchant,
                    category=category,
                    is_essential=is_essential,
                    direction=raw.direction,
                    amount=raw.amount,
                    signed_amount=signed,
                    is_transfer=is_transfer,
                    is_late_night=is_late_night,
                    is_weekend=is_weekend,
                    source_file=raw.source_file,
                )
            )

        self._pair_internal_transfers(normalized)
        self._match_refunds(normalized)
        self._flag_potential_duplicates(normalized)
        return normalized

    def _pair_internal_transfers(self, txns: list[NormalizedTransaction]) -> None:
        """Link outgoing and incoming internal transfers across different accounts."""
        window = timedelta(days=self._thresholds.transfer_match_window_days)
        credits = [t for t in txns if t.is_transfer and t.direction == "credit"]
        matched_ids: set[str] = set()
        for debit in (t for t in txns if t.is_transfer and t.direction == "debit"):
            for credit in credits:
                if credit.transaction_id in matched_ids:
                    continue
                if credit.account_code == debit.account_code:
                    continue
                if abs(credit.amount - debit.amount) <= 0.01 and abs(credit.txn_timestamp - debit.txn_timestamp) <= window:
                    debit.linked_txn_id = credit.transaction_id
                    credit.linked_txn_id = debit.transaction_id
                    matched_ids.add(credit.transaction_id)
                    break

    def _match_refunds(self, txns: list[NormalizedTransaction]) -> None:
        """Match refunds/reversals to prior debits with the same merchant and amount."""
        window = timedelta(days=self._thresholds.refund_match_window_days)
        used_debits: set[str] = set()
        debits = [t for t in txns if t.direction == "debit" and not t.is_transfer]
        for credit in (t for t in txns if t.direction == "credit" and not t.is_transfer and t.category != "Income"):
            desc_upper = credit.raw_description.upper()
            hint_refund = any(k in desc_upper for k in ("REFUND", "REVERSAL", "REV", "CASHBACK"))
            for debit in debits:
                if debit.transaction_id in used_debits:
                    continue
                if debit.merchant != credit.merchant:
                    continue
                if abs(debit.amount - credit.amount) > 0.01:
                    continue
                delta = credit.txn_timestamp - debit.txn_timestamp
                if timedelta(0) <= delta <= window:
                    credit.is_refund = True
                    credit.linked_txn_id = debit.transaction_id
                    credit.category = debit.category
                    credit.is_essential = debit.is_essential
                    used_debits.add(debit.transaction_id)
                    break
            if hint_refund and not credit.is_refund:
                credit.is_refund = True

    def _flag_potential_duplicates(self, txns: list[NormalizedTransaction]) -> None:
        """Flag accidental duplicate debits (same merchant, account, amount within N hours)."""
        window = timedelta(hours=self._thresholds.duplicate_window_hours)
        last_seen: dict[tuple[str, str, float], NormalizedTransaction] = {}
        for txn in txns:
            if txn.direction != "debit" or txn.is_transfer:
                continue
            key = (txn.account_code, txn.merchant, round(txn.amount, 2))
            prev = last_seen.get(key)
            if prev is not None and (txn.txn_timestamp - prev.txn_timestamp) <= window:
                txn.is_potential_dup = True
                txn.linked_txn_id = prev.transaction_id
            last_seen[key] = txn
