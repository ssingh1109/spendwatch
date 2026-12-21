"""Object-oriented statement parsers with a common base contract.

Demonstrates Template Method / Factory patterns so adding a new bank export
only requires subclassing BaseStatementParser and registering its filename key.
"""

from __future__ import annotations

import csv
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path

from spendwatch.domain.models import Direction, RawTransaction


def _parse_float(value: str | None) -> float:
    if value is None:
        return 0.0
    cleaned = value.strip().replace(",", "").replace("₹", "")
    return float(cleaned) if cleaned else 0.0


class BaseStatementParser(ABC):
    """Abstract base class for parsing heterogeneous financial CSV exports."""

    account_code: str

    def parse_file(self, path: Path) -> list[RawTransaction]:
        """Read a CSV statement and parse each row into a RawTransaction."""
        records: list[RawTransaction] = []
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for idx, row in enumerate(reader, start=1):
                parsed = self.parse_row(row, source_file=path.name, row_num=idx)
                if parsed is not None:
                    records.append(parsed)
        return records

    @abstractmethod
    def parse_row(self, row: dict[str, str], source_file: str, row_num: int) -> RawTransaction | None:
        """Convert one raw CSV row dict into a standardized RawTransaction."""


class HDFCStatementParser(BaseStatementParser):
    """Parser for HDFC-style split Debit/Credit bank statements."""

    account_code = "hdfc_salary"

    def parse_row(self, row: dict[str, str], source_file: str, row_num: int) -> RawTransaction | None:
        debit = _parse_float(row.get("Debit Amount"))
        credit = _parse_float(row.get("Credit Amount"))
        if debit == 0 and credit == 0:
            return None
        direction: Direction = "debit" if debit > 0 else "credit"
        amount = debit if debit > 0 else credit
        ts = datetime.strptime(f"{row['Date'].strip()} {row['Time'].strip()}", "%d/%m/%Y %H:%M")
        ref = row.get("Chq/Ref Number", "").strip() or f"HDFC-{row_num}"
        return RawTransaction(
            transaction_id=ref,
            account_code=self.account_code,
            txn_timestamp=ts,
            raw_description=row["Narration"].strip(),
            direction=direction,
            amount=amount,
            source_file=source_file,
        )


class ICICIStatementParser(BaseStatementParser):
    """Parser for ICICI-style Type (DR/CR) + Amount bank statements."""

    account_code = "icici_secondary"

    def parse_row(self, row: dict[str, str], source_file: str, row_num: int) -> RawTransaction | None:
        amount = _parse_float(row.get("Amount"))
        if amount == 0:
            return None
        flow = row["Type"].strip().upper()
        direction: Direction = "debit" if flow in {"DR", "DEBIT"} else "credit"
        ts = datetime.strptime(f"{row['Txn Date'].strip()} {row['Txn Time'].strip()}", "%Y-%m-%d %H:%M")
        ref = row.get("Reference ID", "").strip() or f"ICIC-{row_num}"
        return RawTransaction(
            transaction_id=ref,
            account_code=self.account_code,
            txn_timestamp=ts,
            raw_description=row["Description"].strip(),
            direction=direction,
            amount=amount,
            source_file=source_file,
        )


class CreditCardStatementParser(BaseStatementParser):
    """Parser for monthly credit card statements (dd-Mon-YYYY format)."""

    account_code = "credit_card"

    def parse_row(self, row: dict[str, str], source_file: str, row_num: int) -> RawTransaction | None:
        amount = _parse_float(row.get("INR Amount"))
        if amount == 0:
            return None
        drcr = row["DR/CR"].strip().upper()
        direction: Direction = "debit" if drcr == "DR" else "credit"
        ts = datetime.strptime(f"{row['Posting Date'].strip()} {row['Time'].strip()}", "%d-%b-%Y %H:%M")
        ref = row.get("Card Ref", "").strip() or f"CC-{row_num}"
        return RawTransaction(
            transaction_id=ref,
            account_code=self.account_code,
            txn_timestamp=ts,
            raw_description=row["Merchant Name"].strip(),
            direction=direction,
            amount=amount,
            source_file=source_file,
        )


class UPIWalletParser(BaseStatementParser):
    """Parser for UPI / digital wallet transaction exports."""

    account_code = "upi_wallet"

    def parse_row(self, row: dict[str, str], source_file: str, row_num: int) -> RawTransaction | None:
        amount = _parse_float(row.get("value_inr"))
        if amount == 0:
            return None
        flow = row["flow"].strip().upper()
        direction: Direction = "debit" if flow in {"DR", "DEBIT"} else "credit"
        ts = datetime.strptime(row["timestamp"].strip(), "%Y-%m-%d %H:%M:%S")
        ref = row.get("upi_txn_id", "").strip() or f"UPI-{row_num}"
        return RawTransaction(
            transaction_id=ref,
            account_code=self.account_code,
            txn_timestamp=ts,
            raw_description=row["payee_raw"].strip(),
            direction=direction,
            amount=amount,
            source_file=source_file,
        )


class StatementParserFactory:
    """Registry mapping filename patterns to concrete BaseStatementParser instances."""

    _REGISTRY: dict[str, type[BaseStatementParser]] = {
        "hdfc_salary": HDFCStatementParser,
        "icici_secondary": ICICIStatementParser,
        "credit_card": CreditCardStatementParser,
        "upi_wallet": UPIWalletParser,
    }

    @classmethod
    def for_file(cls, path: Path) -> BaseStatementParser:
        """Select the right parser based on filename stem."""
        name = path.stem.lower()
        for key, parser_cls in cls._REGISTRY.items():
            if key in name:
                return parser_cls()
        raise ValueError(f"No statement parser registered for file: {path.name}")
