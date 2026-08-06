"""
master_data.py
Master reference data for the synthetic SAP dataset.
Every generated transaction references these dictionaries.
This is analogous to the SAP customizing tables that define
the structure of a real SAP system.
"""

# ── Company Codes (BUKRS) ─────────────────────────────────────────────────────
# Each company code maps to a legal entity and a province.
# 1000 = HoldCo (Ontario) — consolidates all entities
# 2000 = OpCo West (Alberta)
# 3000 = OpCo East (Quebec)
# 4000 = OpCo Ontario (subsidiary of HoldCo)
COMPANY_CODES = {
    "1000": {"name": "FinCo Holdings Inc.",       "province": "ON", "currency": "CAD", "is_holdco": True},
    "2000": {"name": "FinCo West Operations Ltd.", "province": "AB", "currency": "CAD", "is_holdco": False},
    "3000": {"name": "FinCo Est Operations Inc.",  "province": "QC", "currency": "CAD", "is_holdco": False},
    "4000": {"name": "FinCo Ontario Services Ltd.","province": "ON", "currency": "CAD", "is_holdco": False},
}

# ── Chart of Accounts (HKONT) ─────────────────────────────────────────────────
# GL accounts grouped by category.
# account_category maps to the Power BI dashboard segments:
#   Revenue, COGS, OpEx, CapEx, Debt, Asset, Liability, Equity
CHART_OF_ACCOUNTS = {
    # Revenue accounts (4xxxxx)
    "410000": {"name": "Product Revenue — Domestic",    "category": "Revenue",    "normal_balance": "credit"},
    "411000": {"name": "Product Revenue — Export",      "category": "Revenue",    "normal_balance": "credit"},
    "415000": {"name": "Service Revenue — Consulting",  "category": "Revenue",    "normal_balance": "credit"},
    "416000": {"name": "Service Revenue — Maintenance", "category": "Revenue",    "normal_balance": "credit"},
    "419000": {"name": "Intercompany Management Fees",  "category": "Revenue",    "normal_balance": "credit", "is_intercompany": True},
    # COGS accounts (5xxxxx)
    "510000": {"name": "Cost of Goods Sold",            "category": "COGS",       "normal_balance": "debit"},
    "511000": {"name": "Direct Labour",                 "category": "COGS",       "normal_balance": "debit"},
    "515000": {"name": "Freight and Duty",              "category": "COGS",       "normal_balance": "debit"},
    # OpEx accounts (6xxxxx)
    "610000": {"name": "Salaries and Wages",            "category": "OpEx",       "normal_balance": "debit"},
    "611000": {"name": "Employee Benefits",             "category": "OpEx",       "normal_balance": "debit"},
    "620000": {"name": "Rent and Occupancy",            "category": "OpEx",       "normal_balance": "debit"},
    "625000": {"name": "Information Technology",        "category": "OpEx",       "normal_balance": "debit"},
    "630000": {"name": "Marketing and Advertising",     "category": "OpEx",       "normal_balance": "debit"},
    "635000": {"name": "Professional Fees",             "category": "OpEx",       "normal_balance": "debit"},
    "640000": {"name": "Travel and Entertainment",      "category": "OpEx",       "normal_balance": "debit"},
    "650000": {"name": "Depreciation — PP&E",           "category": "OpEx",       "normal_balance": "debit"},
    "651000": {"name": "Amortization — Intangibles",    "category": "OpEx",       "normal_balance": "debit"},
    "660000": {"name": "Intercompany Management Fees",  "category": "OpEx",       "normal_balance": "debit", "is_intercompany": True},
    # CapEx accounts (7xxxxx)
    "710000": {"name": "Capital Expenditure — Equipment","category": "CapEx",     "normal_balance": "debit"},
    "715000": {"name": "Capital Expenditure — Software", "category": "CapEx",     "normal_balance": "debit"},
    "720000": {"name": "ERP Modernization Project",     "category": "CapEx",      "normal_balance": "debit"},
    # Balance Sheet — Assets (1xxxxx)
    "110000": {"name": "Cash and Cash Equivalents",     "category": "Asset",      "normal_balance": "debit"},
    "120000": {"name": "Accounts Receivable — Trade",   "category": "Asset",      "normal_balance": "debit"},
    "121000": {"name": "Accounts Receivable — IC",      "category": "Asset",      "normal_balance": "debit", "is_intercompany": True},
    "130000": {"name": "Inventory",                     "category": "Asset",      "normal_balance": "debit"},
    "150000": {"name": "Property Plant and Equipment",  "category": "Asset",      "normal_balance": "debit"},
    # Balance Sheet — Liabilities (2xxxxx)
    "210000": {"name": "Accounts Payable — Trade",      "category": "Liability",  "normal_balance": "credit"},
    "211000": {"name": "Accrued Payroll",               "category": "Liability",  "normal_balance": "credit"},
    "220000": {"name": "Long-Term Debt",                "category": "Debt",       "normal_balance": "credit"},
    "221000": {"name": "Current Portion of LTD",        "category": "Debt",       "normal_balance": "credit"},
    "230000": {"name": "HST/GST Payable",               "category": "Liability",  "normal_balance": "credit"},
    # Balance Sheet — Equity (3xxxxx)
    "310000": {"name": "Share Capital",                 "category": "Equity",     "normal_balance": "credit"},
    "320000": {"name": "Retained Earnings",             "category": "Equity",     "normal_balance": "credit"},
}

# ── Cost Centres (KOSTL) ──────────────────────────────────────────────────────
# Each cost centre belongs to a company code.
# Format: {DEPARTMENT}-{BUKRS}-{SEQUENCE}
COST_CENTRES = {
    # HoldCo (1000)
    "FIN-1000-001": {"name": "Finance — HoldCo",        "bukrs": "1000", "dept": "Finance"},
    "IT-1000-001":  {"name": "Information Technology",  "bukrs": "1000", "dept": "IT"},
    "EXEC-1000-001":{"name": "Executive",               "bukrs": "1000", "dept": "Executive"},
    # OpCo West (2000)
    "SAL-2000-001": {"name": "Sales — West",            "bukrs": "2000", "dept": "Sales"},
    "OPS-2000-001": {"name": "Operations — West",       "bukrs": "2000", "dept": "Operations"},
    "FIN-2000-001": {"name": "Finance — West",          "bukrs": "2000", "dept": "Finance"},
    "MKT-2000-001": {"name": "Marketing — West",        "bukrs": "2000", "dept": "Marketing"},
    # OpCo East (3000)
    "SAL-3000-001": {"name": "Sales — East",            "bukrs": "3000", "dept": "Sales"},
    "OPS-3000-001": {"name": "Operations — East",       "bukrs": "3000", "dept": "Operations"},
    "FIN-3000-001": {"name": "Finance — East",          "bukrs": "3000", "dept": "Finance"},
    # OpCo Ontario (4000)
    "SAL-4000-001": {"name": "Sales — Ontario",         "bukrs": "4000", "dept": "Sales"},
    "OPS-4000-001": {"name": "Operations — Ontario",    "bukrs": "4000", "dept": "Operations"},
    "FIN-4000-001": {"name": "Finance — Ontario",       "bukrs": "4000", "dept": "Finance"},
    "IT-4000-001":  {"name": "IT — Ontario",            "bukrs": "4000", "dept": "IT"},
    "HR-4000-001":  {"name": "Human Resources",         "bukrs": "4000", "dept": "HR"},
}

# ── Tax Codes (MWSKZ) ─────────────────────────────────────────────────────────
# Province-specific tax codes. Must match BUKRS province.
TAX_CODES = {
    "ON": {"code": "ON-HST", "rate": 0.13,  "name": "Ontario HST 13%"},
    "AB": {"code": "AB-GST", "rate": 0.05,  "name": "Alberta GST 5%"},
    "QC": {"code": "QC-TVQ", "rate": 0.14975, "name": "Quebec GST+QST 14.975%"},
}

# ── Budget Reference (for variance analysis in Power BI) ─────────────────────
# Monthly budget amounts by GL account category, company code, and fiscal year.
# These are loaded into gold.tbl_budget and used for the CFO variance dashboard.
# Values in CAD.
ANNUAL_BUDGET = {
    ("1000", "Revenue", 2024):  18_500_000,
    ("1000", "Revenue", 2025):  20_200_000,
    ("2000", "Revenue", 2024):   9_200_000,
    ("2000", "Revenue", 2025):  10_100_000,
    ("3000", "Revenue", 2024):   7_800_000,
    ("3000", "Revenue", 2025):   8_500_000,
    ("4000", "Revenue", 2024):  11_000_000,
    ("4000", "Revenue", 2025):  12_300_000,
    ("1000", "OpEx",    2024):   5_200_000,
    ("1000", "OpEx",    2025):   5_600_000,
    ("2000", "OpEx",    2024):   3_100_000,
    ("2000", "OpEx",    2025):   3_400_000,
    ("3000", "OpEx",    2024):   2_600_000,
    ("3000", "OpEx",    2025):   2_900_000,
    ("4000", "OpEx",    2024):   3_800_000,
    ("4000", "OpEx",    2025):   4_300_000,
}