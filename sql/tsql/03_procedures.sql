-- ============================================================================
-- SpendWatch Stored Procedures — Microsoft SQL Server (T-SQL)
-- Demonstrates SCD Type 2 upsert pattern for recurring subscription tracking
-- ============================================================================

CREATE OR ALTER PROCEDURE dw.sp_upsert_subscription_scd2
    @merchant_key   INT,
    @account_key    INT,
    @billing_amount DECIMAL(12,2),
    @effective_date DATE,
    @cadence        VARCHAR(20) = 'monthly'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @current_sk     INT;
    DECLARE @current_amount DECIMAL(12,2);

    SELECT
        @current_sk     = subscription_sk,
        @current_amount = billing_amount
    FROM dw.dim_subscription
    WHERE merchant_key = @merchant_key
      AND account_key  = @account_key
      AND is_current   = 1;

    BEGIN TRANSACTION;

    IF @current_sk IS NULL
    BEGIN
        -- Brand new subscription detected
        INSERT INTO dw.dim_subscription (
            merchant_key, account_key, billing_amount, cadence,
            effective_from, effective_to, is_current, previous_amount, price_change_pct
        )
        VALUES (
            @merchant_key, @account_key, @billing_amount, @cadence,
            @effective_date, NULL, 1, NULL, NULL
        );
    END
    ELSE IF ABS(@billing_amount - @current_amount) >= 1.00
    BEGIN
        -- Expire old version and insert new version with hike metadata
        UPDATE dw.dim_subscription
        SET effective_to = DATEADD(DAY, -1, @effective_date),
            is_current   = 0
        WHERE subscription_sk = @current_sk;

        INSERT INTO dw.dim_subscription (
            merchant_key, account_key, billing_amount, cadence,
            effective_from, effective_to, is_current, previous_amount, price_change_pct
        )
        VALUES (
            @merchant_key,
            @account_key,
            @billing_amount,
            @cadence,
            @effective_date,
            NULL,
            1,
            @current_amount,
            CASE WHEN @current_amount > 0
                 THEN ROUND(((@billing_amount - @current_amount) / @current_amount) * 100.0, 2)
                 ELSE NULL END
        );
    END;

    COMMIT TRANSACTION;
END;
GO
