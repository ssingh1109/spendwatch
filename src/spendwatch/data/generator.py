"""Seeded synthetic multi-account statement generator.

Produces realistic, privacy-safe CSV exports across four distinct financial
account schemas with intentional edge cases:
- Internal self-transfers (checking -> checking, checking -> credit card)
- Refunds and failed UPI reversals
- Duplicate accidental debits within 48 hours
- Silent subscription price hikes (Netflix, Spotify, Cloud Storage)
- Overlapping streaming/music subscriptions
- Late-night food delivery creep in Q4
- Seasonal shopping spike in Oct/Nov
"""

from __future__ import annotations

import csv
import random
from calendar import monthrange
from datetime import date, datetime, timedelta
from pathlib import Path

from spendwatch.domain.models import AccountMeta
from spendwatch.logging_config import get_logger

logger = get_logger(__name__)

ACCOUNTS: tuple[AccountMeta, ...] = (
    AccountMeta(
        account_code="hdfc_salary",
        account_name="HDFC Salary Account",
        account_type="checking",
        institution="HDFC Bank",
    ),
    AccountMeta(
        account_code="icici_secondary",
        account_name="ICICI Savings Account",
        account_type="checking",
        institution="ICICI Bank",
    ),
    AccountMeta(
        account_code="credit_card",
        account_name="Rewards Credit Card",
        account_type="credit_card",
        institution="Axis / HDFC Cards",
    ),
    AccountMeta(
        account_code="upi_wallet",
        account_name="Primary UPI Handle",
        account_type="upi_wallet",
        institution="BHIM / UPI",
    ),
)


class SyntheticStatementGenerator:
    """Generates deterministic multi-format statement CSV files."""

    def __init__(self, year: int = 2026, seed: int = 42) -> None:
        self.year = year
        self.rng = random.Random(seed)
        self._seq = 0

    def _next_ref(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}{self.year}{self._seq:06d}"

    def _rand_day(self, month: int, low: int = 1, high: int | None = None) -> date:
        last = monthrange(self.year, month)[1]
        hi = min(high, last) if high is not None else last
        return date(self.year, month, self.rng.randint(low, hi))

    def _rand_ts(self, dt: date, hour_range: tuple[int, int]) -> datetime:
        hour = self.rng.randint(hour_range[0], hour_range[1])
        minute = self.rng.randint(0, 59)
        return datetime(dt.year, dt.month, dt.day, hour, minute)

    def _write_csv(self, path: Path, headers: list[str], rows: list[list[object]]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(headers)
            writer.writerows(rows)

    def generate(self, output_dir: Path) -> list[Path]:
        """Write 4 multi-format CSV files and return their paths."""
        output_dir.mkdir(parents=True, exist_ok=True)

        hdfc_rows: list[list[object]] = []
        icici_rows: list[list[object]] = []
        card_rows: list[list[object]] = []
        upi_rows: list[list[object]] = []

        def add_hdfc(ts: datetime, desc: str, debit: float = 0.0, credit: float = 0.0, ref: str | None = None) -> None:
            hdfc_rows.append([
                ts.strftime("%d/%m/%Y"),
                ts.strftime("%H:%M"),
                desc,
                f"{debit:.2f}" if debit > 0 else "",
                f"{credit:.2f}" if credit > 0 else "",
                ref or self._next_ref("HDFC"),
            ])

        def add_icici(ts: datetime, desc: str, flow: str, amt: float, ref: str | None = None) -> None:
            icici_rows.append([
                ts.strftime("%Y-%m-%d"),
                ts.strftime("%H:%M"),
                desc,
                flow,
                f"{amt:.2f}",
                ref or self._next_ref("ICIC"),
            ])

        def add_card(ts: datetime, merch: str, drcr: str, amt: float, ref: str | None = None) -> None:
            card_rows.append([
                ts.strftime("%d-%b-%Y"),
                ts.strftime("%H:%M"),
                merch,
                drcr,
                f"{amt:.2f}",
                ref or self._next_ref("CC"),
            ])

        def add_upi(ts: datetime, payee: str, flow: str, amt: float, ref: str | None = None) -> None:
            upi_rows.append([
                ts.strftime("%Y-%m-%d %H:%M:%S"),
                payee,
                flow,
                f"{amt:.2f}",
                ref or self._next_ref("UPI"),
            ])

        for month in range(1, 13):
            # 1. Salary & Bank Interest (HDFC Salary)
            salary_amt = 115000.0 if month < 4 else 122000.0
            add_hdfc(datetime(self.year, month, 1, 9, 30), "NEFT CR EMPLOYER PAYROLL HYD", credit=salary_amt)
            if month in (3, 6, 9, 12):
                add_hdfc(datetime(self.year, month, 28, 22, 0), "SAVINGS INT CREDIT QTR", credit=round(self.rng.uniform(620, 980), 2))

            # 2. Fixed housing, SIP & utilities
            add_hdfc(datetime(self.year, month, 3, 10, 15), "IMPS/NOBROKER RENT PAY HYD", debit=24000.0)
            add_hdfc(datetime(self.year, month, 5, 8, 0), "ACH DR ZERODHA SIP MUTUAL FUND", debit=25000.0)
            add_hdfc(datetime(self.year, month, 10, 11, 20), "ACT FIBERNET BROADBAND HYD", debit=1179.0)
            elec_amt = round(self.rng.uniform(1850, 2900) + (900 if month in (4, 5, 6) else 0), 2)
            add_hdfc(datetime(self.year, month, 12, 14, 10), "TSSPDCL ELECTRICITY BILL PAY", debit=elec_amt)
            add_upi(datetime(self.year, month, 14, 13, 5), "UPI/AIRTEL POSTPAID/9981", "DEBIT", 706.82)

            # 3. Internal transfer: HDFC -> ICICI savings buffer
            add_hdfc(datetime(self.year, month, 4, 16, 0), "IMPS SELF TRANSFER TO ICICI", debit=12000.0)
            add_icici(datetime(self.year, month, 4, 16, 5), "IMPS OWN ACCOUNT CREDIT HDFC", "CR", 12000.0)

            # 4. Recurring Subscriptions (with intentional silent price hikes + overlap!)
            netflix_amt = 499.0 if month < 7 else 649.0           # +30% silent hike in Jul
            spotify_amt = 119.0 if month < 8 else 139.0           # +16.8% hike in Aug
            icloud_amt = 219.0 if month < 9 else 299.0            # +36.5% hike in Sep
            add_card(datetime(self.year, month, 7, 6, 30), f"ACH DR NETFLIX.COM MUM-{month:02d}", "DR", netflix_amt)
            add_card(datetime(self.year, month, 9, 7, 15), f"POS*SPOTIFY INDIA-{month:02d}", "DR", spotify_amt)
            add_card(datetime(self.year, month, 11, 5, 45), "APPLE ICLOUD+ 200GB HYD", "DR", icloud_amt)
            add_card(datetime(self.year, month, 15, 8, 20), "AMAZON PRIME MEMBERSHIP", "DR", 299.0)
            add_card(datetime(self.year, month, 18, 9, 10), "DISNEY+ HOTSTAR SUPER", "DR", 299.0)
            add_card(datetime(self.year, month, 20, 6, 50), "GOOGLE*YOUTUBE PREMIUM", "DR", 149.0)
            add_card(datetime(self.year, month, 22, 10, 0), "OPENAI CHATGPT PLUS SUB", "DR", 1680.0)

            # Health & fitness
            add_icici(datetime(self.year, month, 6, 7, 45), "CULT.FIT PRO MONTHLY HYD", "DR", 1699.0)
            if self.rng.random() < 0.7:
                dt = self._rand_day(month, 5, 25)
                add_upi(self._rand_ts(dt, (10, 20)), f"UPI/APOLLO PHARMACY/{self.rng.randint(1000,9999)}", "DEBIT", round(self.rng.uniform(320, 1450), 2))

            # 5. Groceries (UPI + ICICI)
            for _ in range(self.rng.randint(6, 9)):
                dt = self._rand_day(month)
                vendor = self.rng.choice([
                    f"UPI/SWIGGY INSTAMART/{self.rng.randint(1000,9999)}",
                    f"UPI/ZEPTO NOW/{self.rng.randint(1000,9999)}",
                    "POS*DMART HYD GACHIBOWLI",
                    "BIGBASKET ONLINE GROCERY",
                ])
                amt = round(self.rng.uniform(420, 1450), 2)
                if "UPI/" in vendor:
                    add_upi(self._rand_ts(dt, (8, 20)), vendor, "DEBIT", amt)
                else:
                    add_icici(self._rand_ts(dt, (10, 20)), vendor, "DR", amt)

            # 6. Food delivery — with realistic Q4 late-night creep!
            n_food = self.rng.randint(7, 10) if month < 10 else self.rng.randint(13, 17)
            for _ in range(n_food):
                dt = self._rand_day(month)
                late_prob = 0.22 if month < 10 else 0.58
                hours = (21, 23) if self.rng.random() < late_prob else (12, 20)
                vendor = self.rng.choice([
                    f"POS*SWIGGY-HYD-{self.rng.randint(10000,99999)}",
                    f"UPI/Zomato Orders/{self.rng.randint(10000,99999)}",
                ])
                amt = round(self.rng.uniform(280, 760) * (1.18 if month >= 10 else 1.0), 2)
                if vendor.startswith("UPI/"):
                    add_upi(self._rand_ts(dt, hours), vendor, "DEBIT", amt)
                else:
                    add_card(self._rand_ts(dt, hours), vendor, "DR", amt)

            # 7. Dining & coffee
            for _ in range(self.rng.randint(4, 7)):
                dt = self._rand_day(month)
                vendor = self.rng.choice([
                    "THIRD WAVE COFFEE JUBILEE",
                    "STARBUCKS INDIA HYD",
                    "BLUE TOKAI ROASTERS",
                    "PARADISE BIRYANI HYD",
                    "DOMINOS PIZZA ONLINE",
                ])
                amt = round(self.rng.uniform(260, 1250), 2)
                target = self.rng.choice(["upi", "card"])
                if target == "upi":
                    add_upi(self._rand_ts(dt, (10, 22)), f"UPI/{vendor}/{self.rng.randint(100,999)}", "DEBIT", amt)
                else:
                    add_card(self._rand_ts(dt, (11, 22)), vendor, "DR", amt)

            # 8. Transport
            for _ in range(self.rng.randint(5, 9)):
                dt = self._rand_day(month)
                vendor = self.rng.choice([
                    f"UPI/UBER INDIA/{self.rng.randint(1000,9999)}",
                    f"UPI/RAPIDO AUTO/{self.rng.randint(1000,9999)}",
                    "HMRL HYD METRO RECHARGE",
                    "HPCL PETROL PUMP HYD",
                ])
                amt = round(self.rng.uniform(140, 1100) if "PETROL" not in vendor else self.rng.uniform(1200, 2100), 2)
                add_upi(self._rand_ts(dt, (8, 21)), vendor, "DEBIT", amt)

            # 9. Shopping (with festive spike in Oct-Nov)
            n_shop = self.rng.randint(2, 4) if month not in (10, 11) else self.rng.randint(5, 7)
            for _ in range(n_shop):
                dt = self._rand_day(month)
                vendor = self.rng.choice([
                    f"AMAZON PAY INDIA-{self.rng.randint(1000,9999)}",
                    "FLIPKART INTERNET PVT LTD",
                    "MYNTRA DESIGNS BANGALORE",
                    "CROMA ELECTRONICS HYD",
                ])
                mult = 1.65 if month in (10, 11) else 1.0
                amt = round(self.rng.uniform(799, 3200) * mult, 2)
                add_card(self._rand_ts(dt, (11, 23)), vendor, "DR", amt)

            # 10. Credit card bill settlement (internal transfer pair — excluded from net spend!)
            bill_amt = round(sum(float(r[4]) for r in card_rows if r[3] == "DR" and datetime.strptime(str(r[0]), "%d-%b-%Y").month == month), 2)
            bill_date = datetime(self.year, month, 26, 17, 30)
            add_hdfc(bill_date, "CRED CC BILL PAY SETTLEMENT", debit=bill_amt)
            add_card(bill_date + timedelta(minutes=12), "CRED CC BILL PAY RECEIVED", "CR", bill_amt)

            # 11. Intentional realistic edge cases (duplicates & refunds)
            if month == 5:
                dup_ts = datetime(self.year, 5, 16, 21, 14)
                add_card(dup_ts, "POS*SWIGGY-HYD-55102", "DR", 849.00)
                add_card(dup_ts + timedelta(minutes=7), "POS*SWIGGY-HYD-55102", "DR", 849.00)
            if month == 9:
                dup_ts = datetime(self.year, 9, 19, 16, 40)
                add_upi(dup_ts, "UPI/STARBUCKS INDIA HYD/7712", "DEBIT", 420.00)
                add_upi(dup_ts + timedelta(hours=18), "UPI/STARBUCKS INDIA HYD/7712", "DEBIT", 420.00)
            if month in (2, 6, 8, 11):
                ref_dt = datetime(self.year, month, 13, 15, 20)
                refund_amt = 1899.00 if month in (2, 11) else 540.00
                desc = "AMAZON PAY INDIA-9912" if month in (2, 11) else "UPI/Zomato Orders/88412"
                if month in (2, 11):
                    add_card(ref_dt, desc, "DR", refund_amt)
                    add_card(ref_dt + timedelta(days=3), desc + " REFUND", "CR", refund_amt)
                else:
                    add_upi(ref_dt, desc, "DEBIT", refund_amt)
                    add_upi(ref_dt + timedelta(days=1), desc + " REVERSAL", "CREDIT", refund_amt)

        paths = [
            output_dir / f"hdfc_salary_{self.year}.csv",
            output_dir / f"icici_secondary_{self.year}.csv",
            output_dir / f"credit_card_{self.year}.csv",
            output_dir / f"upi_wallet_{self.year}.csv",
        ]
        self._write_csv(paths[0], ["Date", "Time", "Narration", "Debit Amount", "Credit Amount", "Chq/Ref Number"], hdfc_rows)
        self._write_csv(paths[1], ["Txn Date", "Txn Time", "Description", "Type", "Amount", "Reference ID"], icici_rows)
        self._write_csv(paths[2], ["Posting Date", "Time", "Merchant Name", "DR/CR", "INR Amount", "Card Ref"], card_rows)
        self._write_csv(paths[3], ["timestamp", "payee_raw", "flow", "value_inr", "upi_txn_id"], upi_rows)

        total = len(hdfc_rows) + len(icici_rows) + len(card_rows) + len(upi_rows)
        logger.info("Generated %d synthetic transactions across %d statement files in %s", total, len(paths), output_dir)
        return paths
