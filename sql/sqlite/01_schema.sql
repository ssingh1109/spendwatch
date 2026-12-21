-- SpendWatch Star Schema — Local SQLite mirror (zero-setup demo adapter)

CREATE TABLE IF NOT EXISTS dim_date (
    date_key     INTEGER PRIMARY KEY,
    full_date    TEXT NOT NULL UNIQUE,
    year_num     INTEGER NOT NULL,
    quarter_num  INTEGER NOT NULL,
    month_num    INTEGER NOT NULL,
    month_name   TEXT NOT NULL,
    year_month   TEXT NOT NULL,
    day_of_week  INTEGER NOT NULL,
    day_name     TEXT NOT NULL,
    is_weekend   INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_account (
    account_key   INTEGER PRIMARY KEY AUTOINCREMENT,
    account_code  TEXT NOT NULL UNIQUE,
    account_name  TEXT NOT NULL,
    account_type  TEXT NOT NULL,
    institution   TEXT NOT NULL,
    currency      TEXT NOT NULL DEFAULT 'INR'
);

CREATE TABLE IF NOT EXISTS dim_category (
    category_key    INTEGER PRIMARY KEY AUTOINCREMENT,
    category_name   TEXT NOT NULL UNIQUE,
    is_essential    INTEGER NOT NULL DEFAULT 1,
    monthly_budget  REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS dim_merchant (
    merchant_key      INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_name    TEXT NOT NULL UNIQUE,
    default_category  TEXT NOT NULL,
    is_essential      INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS dim_subscription (
    subscription_sk   INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_key      INTEGER NOT NULL REFERENCES dim_merchant(merchant_key),
    account_key       INTEGER NOT NULL REFERENCES dim_account(account_key),
    billing_amount    REAL NOT NULL,
    cadence           TEXT NOT NULL DEFAULT 'monthly',
    effective_from    TEXT NOT NULL,
    effective_to      TEXT,
    is_current        INTEGER NOT NULL DEFAULT 1,
    previous_amount   REAL,
    price_change_pct  REAL,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS fact_transactions (
    transaction_sk    INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id    TEXT NOT NULL UNIQUE,
    date_key          INTEGER NOT NULL REFERENCES dim_date(date_key),
    account_key       INTEGER NOT NULL REFERENCES dim_account(account_key),
    merchant_key      INTEGER NOT NULL REFERENCES dim_merchant(merchant_key),
    category_key      INTEGER NOT NULL REFERENCES dim_category(category_key),
    txn_timestamp     TEXT NOT NULL,
    txn_hour          INTEGER NOT NULL,
    raw_description   TEXT NOT NULL,
    direction         TEXT NOT NULL CHECK (direction IN ('debit', 'credit')),
    amount            REAL NOT NULL CHECK (amount >= 0),
    signed_amount     REAL NOT NULL,
    is_transfer       INTEGER NOT NULL DEFAULT 0,
    is_refund         INTEGER NOT NULL DEFAULT 0,
    is_potential_dup  INTEGER NOT NULL DEFAULT 0,
    is_late_night     INTEGER NOT NULL DEFAULT 0,
    is_weekend        INTEGER NOT NULL DEFAULT 0,
    linked_txn_id     TEXT,
    source_file       TEXT NOT NULL,
    loaded_at         TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_fact_date_cat ON fact_transactions(date_key, category_key);
CREATE INDEX IF NOT EXISTS idx_fact_merchant_ts ON fact_transactions(merchant_key, txn_timestamp);

CREATE TABLE IF NOT EXISTS etl_run_audit (
    run_id              INTEGER PRIMARY KEY AUTOINCREMENT,
    run_timestamp       TEXT NOT NULL DEFAULT (datetime('now')),
    rows_ingested       INTEGER NOT NULL,
    rows_excluded_xfer  INTEGER NOT NULL,
    refunds_matched     INTEGER NOT NULL,
    duplicates_flagged  INTEGER NOT NULL,
    dq_status           TEXT NOT NULL,
    notes               TEXT
);
