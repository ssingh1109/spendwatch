"""Unit tests for merchant normalization, self-transfer pairing, refunds, and duplicates."""

from __future__ import annotations

from datetime import datetime

from spendwatch.config import load_settings
from spendwatch.data.normalizer import MerchantNormalizer
from spendwatch.domain.models import RawTransaction


def _normalizer() -> MerchantNormalizer:
    settings = load_settings()
    return MerchantNormalizer(settings.rules, settings.budgets.thresholds)


def test_merchant_specificity_instamart_before_swiggy() -> None:
    norm = _normalizer()
    m1, c1, e1 = norm.classify("UPI/SWIGGY INSTAMART/1029")
    m2, c2, e2 = norm.classify("POS*SWIGGY-HYD-84721")
    assert (m1, c1, e1) == ("Swiggy Instamart", "Groceries", True)
    assert (m2, c2, e2) == ("Swiggy", "Food Delivery", False)


def test_internal_transfer_pairing() -> None:
    raw = [
        RawTransaction(
            transaction_id="T1",
            account_code="hdfc_salary",
            txn_timestamp=datetime(2026, 4, 26, 17, 30),
            raw_description="CRED CC BILL PAY SETTLEMENT",
            direction="debit",
            amount=15000.0,
            source_file="hdfc.csv",
        ),
        RawTransaction(
            transaction_id="T2",
            account_code="credit_card",
            txn_timestamp=datetime(2026, 4, 26, 17, 42),
            raw_description="CRED CC BILL PAY RECEIVED",
            direction="credit",
            amount=15000.0,
            source_file="cc.csv",
        ),
    ]
    out = _normalizer().normalize(raw)
    assert all(t.is_transfer for t in out)
    assert out[0].linked_txn_id == "T2"
    assert out[1].linked_txn_id == "T1"


def test_refund_matching_inherits_original_category() -> None:
    raw = [
        RawTransaction(
            transaction_id="D1",
            account_code="credit_card",
            txn_timestamp=datetime(2026, 2, 13, 15, 20),
            raw_description="AMAZON PAY INDIA-9912",
            direction="debit",
            amount=1899.0,
            source_file="cc.csv",
        ),
        RawTransaction(
            transaction_id="C1",
            account_code="credit_card",
            txn_timestamp=datetime(2026, 2, 16, 15, 20),
            raw_description="AMAZON PAY INDIA-9912 REFUND",
            direction="credit",
            amount=1899.0,
            source_file="cc.csv",
        ),
    ]
    out = {t.transaction_id: t for t in _normalizer().normalize(raw)}
    assert out["C1"].is_refund is True
    assert out["C1"].linked_txn_id == "D1"
    assert out["C1"].category == "Shopping"


def test_duplicate_debit_flagged_within_window() -> None:
    raw = [
        RawTransaction(
            transaction_id="X1",
            account_code="credit_card",
            txn_timestamp=datetime(2026, 5, 16, 21, 14),
            raw_description="POS*SWIGGY-HYD-55102",
            direction="debit",
            amount=849.0,
            source_file="cc.csv",
        ),
        RawTransaction(
            transaction_id="X2",
            account_code="credit_card",
            txn_timestamp=datetime(2026, 5, 16, 21, 21),
            raw_description="POS*SWIGGY-HYD-55102",
            direction="debit",
            amount=849.0,
            source_file="cc.csv",
        ),
    ]
    out = {t.transaction_id: t for t in _normalizer().normalize(raw)}
    assert out["X1"].is_potential_dup is False
    assert out["X2"].is_potential_dup is True
    assert out["X2"].linked_txn_id == "X1"
