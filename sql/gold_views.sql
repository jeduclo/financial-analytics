-- ============================================================
-- gold_views.sql
-- All six Gold layer views for Module 5.
-- Run via VSCode mssql using Entra ID connection.
-- ============================================================

CREATE OR ALTER VIEW gold.vw_trial_balance AS
SELECT
    g.entity_code, g.entity_name, g.province_code,
    g.gl_account, g.account_name, g.account_category,
    g.cost_centre, g.cost_centre_dept,
    g.fiscal_year, g.fiscal_period, g.fiscal_period_sap,
    g.segment, g.is_intercompany,
    SUM(
        CASE
            WHEN g.is_debit = 1 AND coa.normal_balance = 'debit'   THEN  g.amount_cad
            WHEN g.is_debit = 0 AND coa.normal_balance = 'credit'  THEN  g.amount_cad
            WHEN g.is_debit = 1 AND coa.normal_balance = 'credit'  THEN -g.amount_cad
            WHEN g.is_debit = 0 AND coa.normal_balance = 'debit'   THEN -g.amount_cad
            ELSE 0
        END
    )                                               AS net_amount_cad,
    SUM(CASE WHEN g.is_debit = 1 THEN g.amount_cad ELSE 0 END) AS total_debits_cad,
    SUM(CASE WHEN g.is_debit = 0 THEN g.amount_cad ELSE 0 END) AS total_credits_cad,
    COUNT(*)                                        AS transaction_count
FROM gold.stg_sap_ledger g
JOIN gold.tbl_coa_mapping coa ON g.gl_account = coa.gl_account
GROUP BY
    g.entity_code, g.entity_name, g.province_code,
    g.gl_account, g.account_name, g.account_category,
    g.cost_centre, g.cost_centre_dept,
    g.fiscal_year, g.fiscal_period, g.fiscal_period_sap,
    g.segment, g.is_intercompany,
    coa.normal_balance;
GO

CREATE OR ALTER VIEW gold.vw_pl AS
SELECT
    entity_code, entity_name, province_code,
    gl_account, account_name, account_category,
    CASE account_category
        WHEN 'Revenue' THEN '1. Revenue'
        WHEN 'COGS'    THEN '2. Cost of Goods Sold'
        WHEN 'OpEx'    THEN '3. Operating Expenses'
    END                     AS pl_line,
    cost_centre, cost_centre_dept,
    fiscal_year, fiscal_period, segment,
    net_amount_cad, transaction_count
FROM gold.vw_trial_balance
WHERE account_category IN ('Revenue', 'COGS', 'OpEx')
  AND is_intercompany = 0;
GO

CREATE OR ALTER VIEW gold.vw_pl_vs_budget AS
SELECT
    p.entity_code, p.entity_name, p.province_code,
    p.account_category, p.pl_line,
    p.cost_centre, p.cost_centre_dept,
    p.fiscal_year, p.fiscal_period, p.segment,
    SUM(p.net_amount_cad)                                           AS actual_cad,
    MAX(b.budget_amount_cad)                                        AS budget_cad,
    SUM(p.net_amount_cad) - ISNULL(MAX(b.budget_amount_cad), 0)    AS variance_cad,
    CASE
        WHEN ISNULL(MAX(b.budget_amount_cad), 0) = 0 THEN NULL
        ELSE ROUND(
            (SUM(p.net_amount_cad) - MAX(b.budget_amount_cad))
            / MAX(b.budget_amount_cad) * 100, 2)
    END                                                             AS variance_pct
FROM gold.vw_pl p
LEFT JOIN gold.tbl_budget b
    ON  p.entity_code      = b.entity_code
    AND p.account_category = b.account_category
    AND p.fiscal_period    = b.fiscal_period
GROUP BY
    p.entity_code, p.entity_name, p.province_code,
    p.account_category, p.pl_line,
    p.cost_centre, p.cost_centre_dept,
    p.fiscal_year, p.fiscal_period, p.segment;
GO

CREATE OR ALTER VIEW gold.vw_ar_aging AS
SELECT
    ar.invoice_id, ar.customer_id, ar.customer_name,
    ar.sector, ar.entity_code, ar.province_code,
    ar.invoice_date, ar.due_date, ar.payment_terms,
    ar.payment_status, ar.dispute_flag, ar.dso_days,
    ar.amount_cad, ar.ecl_rate,
    ROUND(ar.amount_cad * ar.ecl_rate, 2)           AS ecl_amount_cad,
    DATEDIFF(DAY, ar.due_date, GETDATE())            AS days_overdue,
    CASE
        WHEN DATEDIFF(DAY, ar.due_date, GETDATE()) <= 0  THEN '1 - Current'
        WHEN DATEDIFF(DAY, ar.due_date, GETDATE()) <= 30 THEN '2 - 1 to 30 days'
        WHEN DATEDIFF(DAY, ar.due_date, GETDATE()) <= 60 THEN '3 - 31 to 60 days'
        WHEN DATEDIFF(DAY, ar.due_date, GETDATE()) <= 90 THEN '4 - 61 to 90 days'
        ELSE                                               '5 - Over 90 days'
    END                                              AS aging_bucket,
    CASE
        WHEN ar.ecl_rate >= 0.35 THEN 'High'
        WHEN ar.ecl_rate >= 0.05 THEN 'Medium'
        ELSE                          'Low'
    END                                              AS risk_tier,
    DATEADD(DAY, ar.dso_days, ar.invoice_date)       AS expected_collection_date,
    ar.load_timestamp
FROM gold.stg_ar_invoices ar;
GO

CREATE OR ALTER VIEW gold.vw_working_capital AS
WITH ar_summary AS (
    SELECT
        entity_code,
        FORMAT(invoice_date, 'yyyy-MM')     AS fiscal_period,
        COUNT(*)                            AS invoice_count,
        SUM(amount_cad)                     AS ar_balance_cad,
        AVG(CAST(dso_days AS FLOAT))        AS avg_dso_days,
        SUM(CASE WHEN payment_status IN ('late_30','late_60','late_90','over_90','written_off')
                 THEN 1 ELSE 0 END)         AS late_payment_count,
        SUM(CASE WHEN dispute_flag = 'Y'    THEN 1 ELSE 0 END) AS dispute_count
    FROM gold.stg_ar_invoices
    GROUP BY entity_code, FORMAT(invoice_date, 'yyyy-MM')
),
ap_summary AS (
    SELECT
        entity_code,
        FORMAT(invoice_date, 'yyyy-MM')     AS fiscal_period,
        COUNT(*)                            AS ap_invoice_count,
        SUM(amount_cad)                     AS ap_balance_cad,
        AVG(CAST(
            CASE payment_terms
                WHEN 'NET30' THEN 30
                WHEN 'NET45' THEN 45
                WHEN 'NET60' THEN 60
                ELSE 30
            END + days_paid_after_due
        AS FLOAT))                          AS avg_dpo_days,
        SUM(CASE WHEN paid_late_flag = 'Y'  THEN 1 ELSE 0 END) AS late_ap_count
    FROM gold.stg_ap_invoices
    GROUP BY entity_code, FORMAT(invoice_date, 'yyyy-MM')
),
revenue_summary AS (
    SELECT entity_code, fiscal_period, SUM(net_amount_cad) AS revenue_cad
    FROM gold.vw_pl
    WHERE account_category = 'Revenue'
    GROUP BY entity_code, fiscal_period
)
SELECT
    COALESCE(ar.entity_code, ap.entity_code)        AS entity_code,
    e.entity_name, e.province_code,
    COALESCE(ar.fiscal_period, ap.fiscal_period)    AS fiscal_period,
    ISNULL(ar.invoice_count, 0)                     AS ar_invoice_count,
    ISNULL(ar.ar_balance_cad, 0)                    AS ar_balance_cad,
    ISNULL(ar.avg_dso_days, 0)                      AS avg_dso_days,
    ISNULL(ar.late_payment_count, 0)                AS ar_late_count,
    ISNULL(ar.dispute_count, 0)                     AS ar_dispute_count,
    ISNULL(ap.ap_invoice_count, 0)                  AS ap_invoice_count,
    ISNULL(ap.ap_balance_cad, 0)                    AS ap_balance_cad,
    ISNULL(ap.avg_dpo_days, 0)                      AS avg_dpo_days,
    ISNULL(ap.late_ap_count, 0)                     AS ap_late_count,
    ISNULL(ar.avg_dso_days, 0) - ISNULL(ap.avg_dpo_days, 0) AS cash_conversion_cycle,
    ISNULL(r.revenue_cad, 0)                        AS revenue_cad
FROM ar_summary ar
FULL OUTER JOIN ap_summary ap
    ON  ar.entity_code   = ap.entity_code
    AND ar.fiscal_period = ap.fiscal_period
JOIN gold.tbl_entity_mapping e
    ON  e.entity_code = COALESCE(ar.entity_code, ap.entity_code)
LEFT JOIN revenue_summary r
    ON  r.entity_code   = COALESCE(ar.entity_code, ap.entity_code)
    AND r.fiscal_period = COALESCE(ar.fiscal_period, ap.fiscal_period);
GO

CREATE OR ALTER VIEW gold.vw_capex_tracker AS
WITH capex_monthly AS (
    SELECT
        entity_code, entity_name, province_code,
        gl_account, account_name,
        fiscal_year, fiscal_period,
        SUM(net_amount_cad)     AS monthly_spend_cad,
        COUNT(*)                AS transaction_count
    FROM gold.vw_trial_balance
    WHERE account_category = 'CapEx'
    GROUP BY
        entity_code, entity_name, province_code,
        gl_account, account_name,
        fiscal_year, fiscal_period
)
SELECT
    entity_code, entity_name, province_code,
    gl_account, account_name,
    CASE gl_account
        WHEN '710000' THEN 'Equipment'
        WHEN '715000' THEN 'Software'
        WHEN '720000' THEN 'ERP Modernization'
        ELSE 'Other CapEx'
    END                         AS project_name,
    fiscal_year, fiscal_period,
    monthly_spend_cad, transaction_count,
    SUM(monthly_spend_cad) OVER (
        PARTITION BY entity_code, gl_account, fiscal_year
        ORDER BY fiscal_period
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    )                           AS cumulative_spend_cad,
    CASE gl_account WHEN '720000' THEN 4200000.00 ELSE NULL END AS project_budget_cad,
    CASE gl_account
        WHEN '720000' THEN
            4200000.00 - SUM(monthly_spend_cad) OVER (
                PARTITION BY gl_account
                ORDER BY fiscal_period
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            )
        ELSE NULL
    END                         AS remaining_budget_cad
FROM capex_monthly;
GO

-- Verify all six views exist
SELECT v.name AS view_name, v.create_date
FROM sys.views v
JOIN sys.schemas s ON v.schema_id = s.schema_id
WHERE s.name = 'gold'
ORDER BY v.name;