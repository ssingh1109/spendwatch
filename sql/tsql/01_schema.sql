-- ============================================================================
-- SpendWatch Data Warehouse Schema — Microsoft SQL Server (T-SQL)
-- Star Schema with SCD Type 2 subscription price tracking
-- ============================================================================

IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'dw')
BEGIN
    EXEC('CREATE SCHEMA dw');
END;
GO

-- ----------------------------------------------------------------------------
-- Dimension: Date
-- ----------------------------------------------------------------------------
IF OBJECT_ID('dw.dim_date', 'U') IS NULL
CREATE TABLE dw.dim_date (
    date_key        INT         NOT NULL PRIMARY KEY,   -- YYYYMMDD
    full_date       DATE        NOT NULL UNIQUE,
    year_num        SMALLINT    NOT NULL,
    quarter_num     TINYINT     NOT NULL,
    month_num       TINYINT     NOT NULL,
    month_name      VARCHAR(12) NOT NULL,
    year_month      CHAR(7)     NOT NULL,               -- YYYY-MM
    day_of_week     TINYINT     NOT NULL,               -- 1=Mon .. 7=Sun
    day_name        VARCHAR(12) NOT NULL,
    is_weekend      BIT         NOT NULL
);
GO

-- ----------------------------------------------------------------------------
-- Dimension: Account
-- ----------------------------------------------------------------------------
IF OBJECT_ID('dw.dim_account', 'U') IS NULL
CREATE TABLE dw.dim_account (
    account_key     INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    account_code    VARCHAR(40)       NOT NULL UNIQUE,
    account_name    VARCHAR(100)      NOT NULL,
    account_type    VARCHAR(30)       NOT NULL,         -- checking | credit_card | upi_wallet
    institution     VARCHAR(60)       NOT NULL,
    currency        CHAR(3)           NOT NULL DEFAULT 'INR'
);
GO

-- ----------------------------------------------------------------------------
-- Dimension: Category
-- ----------------------------------------------------------------------------
IF OBJECT_ID('dw.dim_category', 'U') IS NULL
CREATE TABLE dw.dim_category (
    category_key    INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    category_name   VARCHAR(60)       NOT NULL UNIQUE,
    is_essential    BIT               NOT NULL DEFAULT 1,
    monthly_budget  DECIMAL(12,2)     NOT NULL DEFAULT 0.00
);
GO

-- ----------------------------------------------------------------------------
-- Dimension: Merchant
-- ----------------------------------------------------------------------------
IF OBJECT_ID('dw.dim_merchant', 'U') IS NULL
CREATE TABLE dw.dim_merchant (
    merchant_key        INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    canonical_name      VARCHAR(120)      NOT NULL UNIQUE,
    default_category    VARCHAR(60)       NOT NULL,
    is_essential        BIT               NOT NULL DEFAULT 1
);
GO

-- ----------------------------------------------------------------------------
-- Dimension: Subscription (SCD Type 2 for tracking silent price hikes)
-- ----------------------------------------------------------------------------
IF OBJECT_ID('dw.dim_subscription', 'U') IS NULL
CREATE TABLE dw.dim_subscription (
    subscription_sk     INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    merchant_key        INT               NOT NULL FOREIGN KEY REFERENCES dw.dim_merchant(merchant_key),
    account_key         INT               NOT NULL FOREIGN KEY REFERENCES dw.dim_account(account_key),
    billing_amount      DECIMAL(12,2)     NOT NULL,
    cadence             VARCHAR(20)       NOT NULL DEFAULT 'monthly',
    effective_from      DATE              NOT NULL,
    effective_to        DATE              NULL,
    is_current          BIT               NOT NULL DEFAULT 1,
    previous_amount     DECIMAL(12,2)     NULL,
    price_change_pct    DECIMAL(8,2)      NULL,
    created_at          DATETIME2         NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE INDEX IX_dim_subscription_current
    ON dw.dim_subscription (merchant_key, account_key, is_current);
GO

-- ----------------------------------------------------------------------------
-- Fact: Transactions (atomic grain = 1 normalized ledger event)
-- ----------------------------------------------------------------------------
IF OBJECT_ID('dw.fact_transactions', 'U') IS NULL
CREATE TABLE dw.fact_transactions (
    transaction_sk      BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    transaction_id      VARCHAR(80)          NOT NULL UNIQUE,
    date_key            INT                  NOT NULL FOREIGN KEY REFERENCES dw.dim_date(date_key),
    account_key         INT                  NOT NULL FOREIGN KEY REFERENCES dw.dim_account(account_key),
    merchant_key        INT                  NOT NULL FOREIGN KEY REFERENCES dw.dim_merchant(merchant_key),
    category_key        INT                  NOT NULL FOREIGN KEY REFERENCES dw.dim_category(category_key),
    txn_timestamp       DATETIME2            NOT NULL,
    txn_hour            TINYINT              NOT NULL,
    raw_description     VARCHAR(255)         NOT NULL,
    direction           VARCHAR(10)          NOT NULL CHECK (direction IN ('debit', 'credit')),
    amount              DECIMAL(12,2)        NOT NULL CHECK (amount >= 0),
    signed_amount       DECIMAL(12,2)        NOT NULL,   -- credit > 0, debit < 0
    is_transfer         BIT                  NOT NULL DEFAULT 0,
    is_refund           BIT                  NOT NULL DEFAULT 0,
    is_potential_dup    BIT                  NOT NULL DEFAULT 0,
    is_late_night       BIT                  NOT NULL DEFAULT 0,
    is_weekend          BIT                  NOT NULL DEFAULT 0,
    linked_txn_id       VARCHAR(80)          NULL,
    source_file         VARCHAR(150)         NOT NULL,
    loaded_at           DATETIME2            NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE INDEX IX_fact_txn_date_cat
    ON dw.fact_transactions (date_key, category_key)
    INCLUDE (signed_amount, amount, direction, is_transfer, is_refund);
CREATE INDEX IX_fact_txn_merchant_ts
    ON dw.fact_transactions (merchant_key, txn_timestamp)
    INCLUDE (account_key, amount, direction);
GO

-- ----------------------------------------------------------------------------
-- Audit table: Ingestion & Data Quality runs
-- ----------------------------------------------------------------------------
IF OBJECT_ID('dw.etl_run_audit', 'U') IS NULL
CREATE TABLE dw.etl_run_audit (
    run_id              INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    run_timestamp       DATETIME2         NOT NULL DEFAULT SYSUTCDATETIME(),
    rows_ingested       INT               NOT NULL,
    rows_excluded_xfer  INT               NOT NULL,
    refunds_matched     INT               NOT NULL,
    duplicates_flagged  INT               NOT NULL,
    dq_status           VARCHAR(20)       NOT NULL,
    notes               VARCHAR(500)      NULL
);
GO
