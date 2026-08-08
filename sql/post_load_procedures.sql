-- ============================================================
-- post_load_procedures.sql
-- Run once via VSCode mssql using Entra ID connection.
-- ============================================================

CREATE OR ALTER PROCEDURE gold.sp_post_load_processing
AS
BEGIN
    SET NOCOUNT ON;

    -- Back-fill NULL segment on Revenue lines
    UPDATE gold.stg_sap_ledger
    SET    segment = 'B2B'
    WHERE  account_category = 'Revenue'
      AND  (segment IS NULL OR segment = '');

    -- Refresh load_timestamp for all rows in the current batch
    UPDATE gold.stg_sap_ledger
    SET    load_timestamp = SYSUTCDATETIME()
    WHERE  CAST(load_timestamp AS DATE) < CAST(SYSUTCDATETIME() AS DATE);

    -- Return load summary
    SELECT
        COUNT(*)                                              AS total_rows,
        COUNT(DISTINCT entity_code)                           AS entity_count,
        COUNT(DISTINCT fiscal_period)                         AS period_count,
        SUM(CASE WHEN is_intercompany = 1 THEN 1 ELSE 0 END) AS ic_rows,
        MIN(fiscal_period)                                    AS earliest_period,
        MAX(fiscal_period)                                    AS latest_period,
        MAX(load_timestamp)                                   AS load_batch_utc
    FROM gold.stg_sap_ledger;
END;
GO

CREATE OR ALTER PROCEDURE gold.sp_truncate_staging
AS
BEGIN
    SET NOCOUNT ON;
    TRUNCATE TABLE gold.stg_sap_ledger;
    SELECT 'gold.stg_sap_ledger truncated' AS result,
           SYSUTCDATETIME()                AS truncated_at;
END;
GO

-- Verify both procedures exist
SELECT name, create_date
FROM   sys.procedures
WHERE  schema_id = SCHEMA_ID('gold')
ORDER BY name;