-- ============================================================================
-- SpendWatch Analytical Views — Microsoft SQL Server (T-SQL)
-- Showcases CTEs, Window Functions, MoM Variance & SCD2 Price-Hike Reporting
-- ============================================================================

-- Clean spending view (excludes internal transfers to prevent double counting)
CREATE OR ALTER VIEW dw.vw_net_ledger AS
SELECT
    f.transaction_sk,
    f.transaction_id,
    d.full_date,
    d.year_month,
    d.year_num,
    d.month_num,
    d.is_weekend,
    f.txn_hour,
    f.is_late_night,
    a.account_code,
    a.account_name,
    a.account_type,
    m.canonical_name AS merchant,
    c.category_name  AS category,
    c.is_essential,
    c.monthly_budget,
    f.direction,
    f.amount,
    f.signed_amount,
    f.is_refund,
    f.is_potential_dup
FROM dw.fact_transactions f
JOIN dw.dim_date d      ON f.date_key = d.date_key
JOIN dw.dim_account a   ON f.account_key = a.account_key
JOIN dw.dim_merchant m  ON f.merchant_key = m.merchant_key
JOIN dw.dim_category c  ON f.category_key = c.category_key
WHERE f.is_transfer = 0;
GO

-- Monthly Cash-Flow Summary with MoM delta & rolling 3-month spend average
CREATE OR ALTER VIEW dw.vw_monthly_cashflow AS
WITH monthly AS (
    SELECT
        year_month,
        SUM(CASE WHEN category = 'Income' AND direction = 'credit' THEN amount ELSE 0 END) AS total_income,
        SUM(CASE WHEN category = 'Investments' AND direction = 'debit' THEN amount ELSE 0 END) AS total_investments,
        SUM(CASE WHEN category NOT IN ('Income', 'Investments', 'Transfer') THEN -signed_amount ELSE 0 END) AS total_net_spend,
        SUM(CASE WHEN category NOT IN ('Income', 'Investments', 'Transfer') AND is_essential = 1 THEN -signed_amount ELSE 0 END) AS essential_spend,
        SUM(CASE WHEN category NOT IN ('Income', 'Investments', 'Transfer') AND is_essential = 0 THEN -signed_amount ELSE 0 END) AS discretionary_spend
    FROM dw.vw_net_ledger
    GROUP BY year_month
)
SELECT
    year_month,
    total_income,
    total_net_spend,
    essential_spend,
    discretionary_spend,
    total_investments,
    (total_income - total_net_spend) AS net_cash_surplus,
    CAST(
        CASE WHEN total_income > 0
             THEN ((total_income - total_net_spend) / total_income) * 100.0
             ELSE 0 END AS DECIMAL(6,2)
    ) AS savings_rate_pct,
    total_net_spend - LAG(total_net_spend) OVER (ORDER BY year_month) AS mom_spend_delta,
    AVG(total_net_spend) OVER (
        ORDER BY year_month ROWS BETWEEN 3 PRECEDING AND 1 PRECEDING
    ) AS rolling_3m_avg_spend
FROM monthly;
GO

-- Category Budget Variance & Rolling 3-Month Z-Score Anomaly Signal
CREATE OR ALTER VIEW dw.vw_category_variance AS
WITH cat_monthly AS (
    SELECT
        year_month,
        category,
        MAX(monthly_budget) AS monthly_budget,
        SUM(-signed_amount) AS net_spend
    FROM dw.vw_net_ledger
    WHERE category NOT IN ('Income', 'Investments', 'Transfer')
    GROUP BY year_month, category
),
stats AS (
    SELECT
        year_month,
        category,
        monthly_budget,
        net_spend,
        LAG(net_spend) OVER (PARTITION BY category ORDER BY year_month) AS prev_month_spend,
        AVG(net_spend) OVER (
            PARTITION BY category ORDER BY year_month ROWS BETWEEN 3 PRECEDING AND 1 PRECEDING
        ) AS trailing_3m_avg,
        STDEV(net_spend) OVER (
            PARTITION BY category ORDER BY year_month ROWS BETWEEN 3 PRECEDING AND 1 PRECEDING
        ) AS trailing_3m_std
    FROM cat_monthly
)
SELECT
    year_month,
    category,
    monthly_budget,
    net_spend,
    (net_spend - monthly_budget) AS budget_variance,
    (net_spend - prev_month_spend) AS mom_delta,
    trailing_3m_avg,
    CASE
        WHEN trailing_3m_std > 0
            THEN CAST((net_spend - trailing_3m_avg) / trailing_3m_std AS DECIMAL(6,2))
        ELSE NULL
    END AS zscore_vs_3m
FROM stats;
GO

-- SCD Type 2 Active Subscription & Price Hike Report
CREATE OR ALTER VIEW dw.vw_subscription_price_hikes AS
SELECT
    m.canonical_name AS merchant,
    a.account_name,
    s.cadence,
    s.previous_amount,
    s.billing_amount AS current_amount,
    (s.billing_amount - s.previous_amount) AS monthly_hike,
    (s.billing_amount - s.previous_amount) * 12 AS annualized_impact,
    s.price_change_pct,
    s.effective_from
FROM dw.dim_subscription s
JOIN dw.dim_merchant m ON s.merchant_key = m.merchant_key
JOIN dw.dim_account a  ON s.account_key = a.account_key
WHERE s.is_current = 1
  AND s.previous_amount IS NOT NULL
  AND s.billing_amount > s.previous_amount;
GO
