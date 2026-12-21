"""Repository pattern over the SpendWatch star schema.

Provides:
- SQLiteWarehouseRepository: zero-setup local warehouse for instant execution/tests
- SQLServerWarehouseRepository: production-style Microsoft SQL Server (T-SQL) adapter
"""

from __future__ import annotations

import sqlite3
from abc import ABC, abstractmethod
from collections.abc import Iterable
from datetime import date
from pathlib import Path

import pandas as pd

from spendwatch.domain.models import (
    AccountMeta,
    DataQualityReport,
    NormalizedTransaction,
    SubscriptionRecord,
)


def _date_row(dt: date) -> tuple[object, ...]:
    return (
        int(dt.strftime("%Y%m%d")),
        dt.isoformat(),
        dt.year,
        (dt.month - 1) // 3 + 1,
        dt.month,
        dt.strftime("%b"),
        dt.strftime("%Y-%m"),
        dt.isoweekday(),
        dt.strftime("%a"),
        1 if dt.isoweekday() >= 6 else 0,
    )


class WarehouseRepository(ABC):
    """Abstract contract for loading and querying the SpendWatch star schema."""

    @abstractmethod
    def initialize_schema(self) -> None:
        """Create schema tables and views if they do not exist."""

    @abstractmethod
    def upsert_accounts(self, accounts: Iterable[AccountMeta]) -> None:
        """Insert or update account dimension members."""

    @abstractmethod
    def upsert_categories(
        self, budgets: dict[str, float], txns: Iterable[NormalizedTransaction]
    ) -> None:
        """Insert or update category dimension members with monthly budgets."""

    @abstractmethod
    def load_transactions(self, txns: Iterable[NormalizedTransaction]) -> int:
        """Idempotently load normalized transactions and return rows processed."""

    @abstractmethod
    def sync_subscriptions_scd2(self, subscriptions: Iterable[SubscriptionRecord]) -> None:
        """Persist subscription price versions using SCD Type 2 semantics."""

    @abstractmethod
    def record_audit(self, dq_report: DataQualityReport, notes: str = "") -> None:
        """Write an ETL audit record."""

    @abstractmethod
    def fetch_net_ledger(self) -> pd.DataFrame:
        """Return joined analytical ledger excluding internal self-transfers."""

    @abstractmethod
    def fetch_subscription_history(self) -> pd.DataFrame:
        """Return full SCD Type 2 subscription history joined to merchant and account."""

    @abstractmethod
    def fetch_audit_log(self) -> pd.DataFrame:
        """Return ETL ingestion audit log ordered newest first."""


class SQLiteWarehouseRepository(WarehouseRepository):
    """Zero-setup SQLite warehouse mirroring the T-SQL star schema."""

    def __init__(self, db_path: Path, schema_sql_path: Path | None = None) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        default_sql = Path(__file__).resolve().parents[3] / "sql" / "sqlite" / "01_schema.sql"
        self.schema_sql_path = schema_sql_path or default_sql

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def initialize_schema(self) -> None:
        sql = self.schema_sql_path.read_text(encoding="utf-8")
        with self._connect() as conn:
            conn.executescript(sql)

    def upsert_accounts(self, accounts: Iterable[AccountMeta]) -> None:
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO dim_account (account_code, account_name, account_type, institution, currency)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(account_code) DO UPDATE SET
                    account_name = excluded.account_name,
                    account_type = excluded.account_type,
                    institution  = excluded.institution,
                    currency     = excluded.currency
                """,
                [(a.account_code, a.account_name, a.account_type, a.institution, a.currency) for a in accounts],
            )

    def upsert_categories(
        self, budgets: dict[str, float], txns: Iterable[NormalizedTransaction]
    ) -> None:
        essential_map: dict[str, bool] = {}
        for txn in txns:
            essential_map.setdefault(txn.category, txn.is_essential)
        for cat in budgets:
            essential_map.setdefault(cat, cat in {"Housing", "Utilities", "Groceries", "Health & Fitness", "Investments"})
        rows = [
            (cat, 1 if is_ess else 0, float(budgets.get(cat, 0.0)))
            for cat, is_ess in sorted(essential_map.items())
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO dim_category (category_name, is_essential, monthly_budget)
                VALUES (?, ?, ?)
                ON CONFLICT(category_name) DO UPDATE SET
                    is_essential   = excluded.is_essential,
                    monthly_budget = excluded.monthly_budget
                """,
                rows,
            )

    def load_transactions(self, txns: Iterable[NormalizedTransaction]) -> int:
        txn_list = list(txns)
        if not txn_list:
            return 0
        with self._connect() as conn:
            # Upsert dim_date
            unique_dates = {t.txn_date for t in txn_list}
            conn.executemany(
                """
                INSERT OR IGNORE INTO dim_date (
                    date_key, full_date, year_num, quarter_num, month_num,
                    month_name, year_month, day_of_week, day_name, is_weekend
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [_date_row(dt) for dt in sorted(unique_dates)],
            )

            # Upsert dim_merchant
            merchant_meta: dict[str, tuple[str, int]] = {}
            for t in txn_list:
                merchant_meta.setdefault(t.merchant, (t.category, 1 if t.is_essential else 0))
            conn.executemany(
                """
                INSERT INTO dim_merchant (canonical_name, default_category, is_essential)
                VALUES (?, ?, ?)
                ON CONFLICT(canonical_name) DO UPDATE SET
                    default_category = excluded.default_category,
                    is_essential     = excluded.is_essential
                """,
                [(m, cat, ess) for m, (cat, ess) in sorted(merchant_meta.items())],
            )

            acct_keys = dict(conn.execute("SELECT account_code, account_key FROM dim_account").fetchall())
            cat_keys = dict(conn.execute("SELECT category_name, category_key FROM dim_category").fetchall())
            merch_keys = dict(conn.execute("SELECT canonical_name, merchant_key FROM dim_merchant").fetchall())

            fact_rows = [
                (
                    t.transaction_id,
                    int(t.txn_date.strftime("%Y%m%d")),
                    acct_keys[t.account_code],
                    merch_keys[t.merchant],
                    cat_keys[t.category],
                    t.txn_timestamp.isoformat(sep=" "),
                    t.txn_hour,
                    t.raw_description,
                    t.direction,
                    t.amount,
                    t.signed_amount,
                    1 if t.is_transfer else 0,
                    1 if t.is_refund else 0,
                    1 if t.is_potential_dup else 0,
                    1 if t.is_late_night else 0,
                    1 if t.is_weekend else 0,
                    t.linked_txn_id,
                    t.source_file,
                )
                for t in txn_list
            ]
            conn.executemany(
                """
                INSERT INTO fact_transactions (
                    transaction_id, date_key, account_key, merchant_key, category_key,
                    txn_timestamp, txn_hour, raw_description, direction, amount,
                    signed_amount, is_transfer, is_refund, is_potential_dup,
                    is_late_night, is_weekend, linked_txn_id, source_file
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(transaction_id) DO UPDATE SET
                    merchant_key     = excluded.merchant_key,
                    category_key     = excluded.category_key,
                    signed_amount    = excluded.signed_amount,
                    is_transfer      = excluded.is_transfer,
                    is_refund        = excluded.is_refund,
                    is_potential_dup = excluded.is_potential_dup,
                    is_late_night    = excluded.is_late_night,
                    is_weekend       = excluded.is_weekend,
                    linked_txn_id    = excluded.linked_txn_id
                """,
                fact_rows,
            )
        return len(fact_rows)

    def sync_subscriptions_scd2(self, subscriptions: Iterable[SubscriptionRecord]) -> None:
        """Rebuild SCD Type 2 version history for all detected subscription records."""
        sub_list = sorted(subscriptions, key=lambda s: (s.merchant, s.account_code, s.effective_from))
        with self._connect() as conn:
            acct_keys = dict(conn.execute("SELECT account_code, account_key FROM dim_account").fetchall())
            merch_keys = dict(conn.execute("SELECT canonical_name, merchant_key FROM dim_merchant").fetchall())

            # Refresh dimension cleanly from chronological version sequence
            conn.execute("DELETE FROM dim_subscription")
            for sub in sub_list:
                m_key = merch_keys.get(sub.merchant)
                a_key = acct_keys.get(sub.account_code)
                if m_key is None or a_key is None:
                    continue
                eff_to = sub.effective_to.isoformat() if sub.effective_to else None
                conn.execute(
                    """
                    INSERT INTO dim_subscription (
                        merchant_key, account_key, billing_amount, cadence,
                        effective_from, effective_to, is_current, previous_amount, price_change_pct
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        m_key,
                        a_key,
                        sub.billing_amount,
                        sub.cadence,
                        sub.effective_from.isoformat(),
                        eff_to,
                        1 if sub.is_current else 0,
                        sub.previous_amount,
                        sub.price_change_pct,
                    ),
                )

    def record_audit(self, dq_report: DataQualityReport, notes: str = "") -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO etl_run_audit (
                    rows_ingested, rows_excluded_xfer, refunds_matched,
                    duplicates_flagged, dq_status, notes
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    dq_report.total_rows,
                    dq_report.transfers_excluded,
                    dq_report.refunds_matched,
                    dq_report.potential_duplicates_flagged,
                    "PASS" if dq_report.passed else "FAIL",
                    notes,
                ),
            )

    def fetch_net_ledger(self) -> pd.DataFrame:
        query = """
            SELECT
                f.transaction_id,
                d.full_date,
                d.year_month,
                d.year_num,
                d.month_num,
                d.month_name,
                d.day_name,
                d.is_weekend,
                f.txn_timestamp,
                f.txn_hour,
                f.is_late_night,
                a.account_code,
                a.account_name,
                a.account_type,
                m.canonical_name AS merchant,
                c.category_name  AS category,
                c.is_essential,
                c.monthly_budget,
                f.raw_description,
                f.direction,
                f.amount,
                f.signed_amount,
                f.is_refund,
                f.is_potential_dup,
                f.linked_txn_id
            FROM fact_transactions f
            JOIN dim_date d      ON f.date_key = d.date_key
            JOIN dim_account a   ON f.account_key = a.account_key
            JOIN dim_merchant m  ON f.merchant_key = m.merchant_key
            JOIN dim_category c  ON f.category_key = c.category_key
            WHERE f.is_transfer = 0
            ORDER BY f.txn_timestamp, f.transaction_id
        """
        with self._connect() as conn:
            df = pd.read_sql_query(query, conn)
        if not df.empty:
            df["full_date"] = pd.to_datetime(df["full_date"])
            df["txn_timestamp"] = pd.to_datetime(df["txn_timestamp"])
            for col in ("is_weekend", "is_late_night", "is_essential", "is_refund", "is_potential_dup"):
                df[col] = df[col].astype(bool)
        return df

    def fetch_subscription_history(self) -> pd.DataFrame:
        query = """
            SELECT
                s.subscription_sk,
                m.canonical_name AS merchant,
                a.account_code,
                a.account_name,
                s.billing_amount,
                s.previous_amount,
                s.price_change_pct,
                s.cadence,
                s.effective_from,
                s.effective_to,
                s.is_current
            FROM dim_subscription s
            JOIN dim_merchant m ON s.merchant_key = m.merchant_key
            JOIN dim_account a  ON s.account_key = a.account_key
            ORDER BY m.canonical_name, s.effective_from
        """
        with self._connect() as conn:
            df = pd.read_sql_query(query, conn)
        if not df.empty:
            df["is_current"] = df["is_current"].astype(bool)
        return df

    def fetch_audit_log(self) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query("SELECT * FROM etl_run_audit ORDER BY run_id DESC", conn)

    def count_transfers(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM fact_transactions WHERE is_transfer = 1").fetchone()
            return int(row[0]) if row else 0


class SQLServerWarehouseRepository(WarehouseRepository):
    """Microsoft SQL Server (T-SQL) adapter using SQLAlchemy + pyodbc.

    Connects via an ODBC connection URL such as:
    ``mssql+pyodbc://sa:Password@localhost:1433/SpendWatch?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes``
    """

    def __init__(self, connection_url: str) -> None:
        try:
            from sqlalchemy import create_engine, text
        except ImportError as exc:
            raise ImportError(
                "Install optional SQL Server dependencies: pip install 'spendwatch[sqlserver]'"
            ) from exc
        self._text = text
        self.engine = create_engine(connection_url, fast_executemany=True)

    def initialize_schema(self) -> None:
        sql_dir = Path(__file__).resolve().parents[3] / "sql" / "tsql"
        for filename in ("01_schema.sql", "02_views.sql", "03_procedures.sql"):
            raw = (sql_dir / filename).read_text(encoding="utf-8")
            batches = [b.strip() for b in raw.split("\nGO") if b.strip()]
            with self.engine.begin() as conn:
                for batch in batches:
                    conn.execute(self._text(batch))

    def upsert_accounts(self, accounts: Iterable[AccountMeta]) -> None:
        stmt = self._text(
            """
            MERGE dw.dim_account AS target
            USING (SELECT :code AS account_code, :name AS account_name,
                          :atype AS account_type, :inst AS institution, :curr AS currency) AS src
            ON target.account_code = src.account_code
            WHEN MATCHED THEN
                UPDATE SET account_name = src.account_name, account_type = src.account_type,
                           institution = src.institution, currency = src.currency
            WHEN NOT MATCHED THEN
                INSERT (account_code, account_name, account_type, institution, currency)
                VALUES (src.account_code, src.account_name, src.account_type, src.institution, src.currency);
            """
        )
        with self.engine.begin() as conn:
            for a in accounts:
                conn.execute(
                    stmt,
                    {"code": a.account_code, "name": a.account_name, "atype": a.account_type, "inst": a.institution, "curr": a.currency},
                )

    def upsert_categories(
        self, budgets: dict[str, float], txns: Iterable[NormalizedTransaction]
    ) -> None:
        essential_map: dict[str, bool] = {}
        for txn in txns:
            essential_map.setdefault(txn.category, txn.is_essential)
        stmt = self._text(
            """
            MERGE dw.dim_category AS target
            USING (SELECT :name AS category_name, :ess AS is_essential, :bud AS monthly_budget) AS src
            ON target.category_name = src.category_name
            WHEN MATCHED THEN
                UPDATE SET is_essential = src.is_essential, monthly_budget = src.monthly_budget
            WHEN NOT MATCHED THEN
                INSERT (category_name, is_essential, monthly_budget)
                VALUES (src.category_name, src.is_essential, src.monthly_budget);
            """
        )
        with self.engine.begin() as conn:
            for cat, ess in sorted(essential_map.items()):
                conn.execute(stmt, {"name": cat, "ess": int(ess), "bud": float(budgets.get(cat, 0.0))})

    def load_transactions(self, txns: Iterable[NormalizedTransaction]) -> int:
        txn_list = list(txns)
        if not txn_list:
            return 0
        with self.engine.begin() as conn:
            for dt in sorted({t.txn_date for t in txn_list}):
                conn.execute(
                    self._text(
                        """
                        IF NOT EXISTS (SELECT 1 FROM dw.dim_date WHERE date_key = :dk)
                        INSERT INTO dw.dim_date (date_key, full_date, year_num, quarter_num, month_num,
                                                 month_name, year_month, day_of_week, day_name, is_weekend)
                        VALUES (:dk, :fd, :yr, :qt, :mo, :mn, :ym, :dow, :dn, :wk)
                        """
                    ),
                    dict(zip(("dk", "fd", "yr", "qt", "mo", "mn", "ym", "dow", "dn", "wk"), _date_row(dt), strict=True)),
                )
            for m, cat, ess in sorted({(t.merchant, t.category, int(t.is_essential)) for t in txn_list}):
                conn.execute(
                    self._text(
                        """
                        IF NOT EXISTS (SELECT 1 FROM dw.dim_merchant WHERE canonical_name = :m)
                        INSERT INTO dw.dim_merchant (canonical_name, default_category, is_essential)
                        VALUES (:m, :c, :e)
                        """
                    ),
                    {"m": m, "c": cat, "e": ess},
                )
            acct_keys = dict(conn.execute(self._text("SELECT account_code, account_key FROM dw.dim_account")).fetchall())
            cat_keys = dict(conn.execute(self._text("SELECT category_name, category_key FROM dw.dim_category")).fetchall())
            merch_keys = dict(conn.execute(self._text("SELECT canonical_name, merchant_key FROM dw.dim_merchant")).fetchall())
            merge_sql = self._text(
                """
                MERGE dw.fact_transactions AS target
                USING (SELECT :tid AS transaction_id) AS src
                ON target.transaction_id = src.transaction_id
                WHEN NOT MATCHED THEN
                    INSERT (transaction_id, date_key, account_key, merchant_key, category_key,
                            txn_timestamp, txn_hour, raw_description, direction, amount,
                            signed_amount, is_transfer, is_refund, is_potential_dup,
                            is_late_night, is_weekend, linked_txn_id, source_file)
                    VALUES (:tid, :dk, :ak, :mk, :ck, :ts, :hr, :rd, :dr, :am,
                            :sa, :xt, :rf, :dp, :ln, :wk, :lt, :sf);
                """
            )
            for t in txn_list:
                conn.execute(
                    merge_sql,
                    {
                        "tid": t.transaction_id,
                        "dk": int(t.txn_date.strftime("%Y%m%d")),
                        "ak": acct_keys[t.account_code],
                        "mk": merch_keys[t.merchant],
                        "ck": cat_keys[t.category],
                        "ts": t.txn_timestamp,
                        "hr": t.txn_hour,
                        "rd": t.raw_description,
                        "dr": t.direction,
                        "am": t.amount,
                        "sa": t.signed_amount,
                        "xt": int(t.is_transfer),
                        "rf": int(t.is_refund),
                        "dp": int(t.is_potential_dup),
                        "ln": int(t.is_late_night),
                        "wk": int(t.is_weekend),
                        "lt": t.linked_txn_id,
                        "sf": t.source_file,
                    },
                )
        return len(txn_list)

    def sync_subscriptions_scd2(self, subscriptions: Iterable[SubscriptionRecord]) -> None:
        with self.engine.begin() as conn:
            acct_keys = dict(conn.execute(self._text("SELECT account_code, account_key FROM dw.dim_account")).fetchall())
            merch_keys = dict(conn.execute(self._text("SELECT canonical_name, merchant_key FROM dw.dim_merchant")).fetchall())
            for sub in sorted(subscriptions, key=lambda s: (s.merchant, s.account_code, s.effective_from)):
                m_key = merch_keys.get(sub.merchant)
                a_key = acct_keys.get(sub.account_code)
                if m_key is None or a_key is None:
                    continue
                conn.execute(
                    self._text(
                        "EXEC dw.sp_upsert_subscription_scd2 "
                        "@merchant_key=:mk, @account_key=:ak, @billing_amount=:amt, "
                        "@effective_date=:eff, @cadence=:cad"
                    ),
                    {
                        "mk": m_key,
                        "ak": a_key,
                        "amt": sub.billing_amount,
                        "eff": sub.effective_from,
                        "cad": sub.cadence,
                    },
                )

    def record_audit(self, dq_report: DataQualityReport, notes: str = "") -> None:
        with self.engine.begin() as conn:
            conn.execute(
                self._text(
                    """
                    INSERT INTO dw.etl_run_audit (
                        rows_ingested, rows_excluded_xfer, refunds_matched,
                        duplicates_flagged, dq_status, notes
                    ) VALUES (:r, :x, :rf, :d, :st, :n)
                    """
                ),
                {
                    "r": dq_report.total_rows,
                    "x": dq_report.transfers_excluded,
                    "rf": dq_report.refunds_matched,
                    "d": dq_report.potential_duplicates_flagged,
                    "st": "PASS" if dq_report.passed else "FAIL",
                    "n": notes,
                },
            )

    def fetch_net_ledger(self) -> pd.DataFrame:
        return pd.read_sql("SELECT * FROM dw.vw_net_ledger ORDER BY full_date, transaction_id", self.engine)

    def fetch_subscription_history(self) -> pd.DataFrame:
        return pd.read_sql(
            """
            SELECT m.canonical_name AS merchant, a.account_code, a.account_name,
                   s.billing_amount, s.previous_amount, s.price_change_pct,
                   s.cadence, s.effective_from, s.effective_to, s.is_current
            FROM dw.dim_subscription s
            JOIN dw.dim_merchant m ON s.merchant_key = m.merchant_key
            JOIN dw.dim_account a  ON s.account_key = a.account_key
            ORDER BY m.canonical_name, s.effective_from
            """,
            self.engine,
        )

    def fetch_audit_log(self) -> pd.DataFrame:
        return pd.read_sql("SELECT * FROM dw.etl_run_audit ORDER BY run_id DESC", self.engine)
