"""Core domain models shared across ingestion, warehouse, analytics, and reporting."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Direction = Literal["debit", "credit"]
AccountType = Literal["checking", "credit_card", "upi_wallet"]


class AccountMeta(BaseModel):
    """Metadata describing a financial account."""

    account_code: str
    account_name: str
    account_type: AccountType
    institution: str
    currency: str = "INR"


class RawTransaction(BaseModel):
    """Standardized output produced by every statement parser."""

    transaction_id: str
    account_code: str
    txn_timestamp: datetime
    raw_description: str
    direction: Direction
    amount: float = Field(ge=0.0)
    source_file: str


class NormalizedTransaction(BaseModel):
    """Enriched, deduplicated, and classified transaction ready for warehouse loading."""

    transaction_id: str
    account_code: str
    txn_timestamp: datetime
    txn_date: date
    txn_hour: int
    raw_description: str
    merchant: str
    category: str
    is_essential: bool
    direction: Direction
    amount: float = Field(ge=0.0)
    signed_amount: float
    is_transfer: bool = False
    is_refund: bool = False
    is_potential_dup: bool = False
    is_late_night: bool = False
    is_weekend: bool = False
    linked_txn_id: str | None = None
    source_file: str


class SubscriptionRecord(BaseModel):
    """Detected recurring subscription with SCD Type 2 version attributes."""

    merchant: str
    account_code: str
    billing_amount: float
    previous_amount: float | None = None
    price_change_pct: float | None = None
    cadence: str = "monthly"
    effective_from: date
    effective_to: date | None = None
    is_current: bool = True
    occurrences: int = 0


class LeakFinding(BaseModel):
    """Actionable spend-leak alert surfaced for executive review."""

    leak_type: Literal[
        "price_hike",
        "overlapping_subscription",
        "duplicate_charge",
        "late_night_creep",
        "budget_breach",
        "category_spike",
    ]
    severity: Literal["high", "medium", "low"]
    title: str
    merchant_or_category: str
    monthly_impact: float
    annualized_impact: float
    detail: str


class DataQualityReport(BaseModel):
    """Audit result of automated ingestion quality checks."""

    passed: bool
    total_rows: int
    null_merchant_count: int
    negative_amount_count: int
    duplicate_id_count: int
    transfers_excluded: int
    refunds_matched: int
    potential_duplicates_flagged: int
    issues: list[str] = Field(default_factory=list)
