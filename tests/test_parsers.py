"""Unit tests for OOP statement parsers and factory routing."""

from __future__ import annotations

from pathlib import Path

import pytest

from spendwatch.data.parsers import (
    CreditCardStatementParser,
    HDFCStatementParser,
    ICICIStatementParser,
    StatementParserFactory,
    UPIWalletParser,
)


def test_factory_selects_correct_parser() -> None:
    assert isinstance(StatementParserFactory.for_file(Path("hdfc_salary_2026.csv")), HDFCStatementParser)
    assert isinstance(StatementParserFactory.for_file(Path("icici_secondary_2026.csv")), ICICIStatementParser)
    assert isinstance(StatementParserFactory.for_file(Path("credit_card_2026.csv")), CreditCardStatementParser)
    assert isinstance(StatementParserFactory.for_file(Path("upi_wallet_2026.csv")), UPIWalletParser)


def test_factory_rejects_unknown_file() -> None:
    with pytest.raises(ValueError, match="No statement parser registered"):
        StatementParserFactory.for_file(Path("unknown_bank.csv"))


def test_hdfc_parser_handles_debit_and_credit_rows() -> None:
    parser = HDFCStatementParser()
    debit = parser.parse_row(
        {
            "Date": "03/01/2026",
            "Time": "10:15",
            "Narration": "IMPS/NOBROKER RENT PAY",
            "Debit Amount": "24,000.00",
            "Credit Amount": "",
            "Chq/Ref Number": "HDFC001",
        },
        source_file="hdfc_salary_2026.csv",
        row_num=1,
    )
    assert debit is not None
    assert debit.direction == "debit"
    assert debit.amount == 24000.0

    blank = parser.parse_row(
        {
            "Date": "03/01/2026",
            "Time": "10:15",
            "Narration": "EMPTY",
            "Debit Amount": "",
            "Credit Amount": "",
            "Chq/Ref Number": "HDFC002",
        },
        source_file="hdfc_salary_2026.csv",
        row_num=2,
    )
    assert blank is None


def test_card_and_upi_parsers() -> None:
    card = CreditCardStatementParser().parse_row(
        {
            "Posting Date": "07-Jul-2026",
            "Time": "06:30",
            "Merchant Name": "ACH DR NETFLIX.COM MUM-07",
            "DR/CR": "DR",
            "INR Amount": "649.00",
            "Card Ref": "CC001",
        },
        source_file="credit_card_2026.csv",
        row_num=1,
    )
    assert card is not None and card.amount == 649.0 and card.txn_timestamp.month == 7

    upi = UPIWalletParser().parse_row(
        {
            "timestamp": "2026-09-19 16:40:00",
            "payee_raw": "UPI/STARBUCKS INDIA HYD/7712",
            "flow": "DEBIT",
            "value_inr": "420.00",
            "upi_txn_id": "UPI001",
        },
        source_file="upi_wallet_2026.csv",
        row_num=1,
    )
    assert upi is not None and upi.direction == "debit" and upi.amount == 420.0
