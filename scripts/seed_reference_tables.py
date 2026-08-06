"""
seed_reference_tables.py
Populates the Gold reference tables from master_data.py content.
These tables are Lookup sources in the ADF Mapping Data Flow (Module 3).

Run once after executing sql/gold_schema.sql.
All SQL credentials are retrieved from Key Vault — no plaintext passwords.
"""

import json
import sys
import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pyodbc
from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient

sys.path.insert(0, str(Path(__file__).parent.parent))
from config.master_data import CHART_OF_ACCOUNTS, COMPANY_CODES, ANNUAL_BUDGET


def load_config(path: str = ".env") -> dict:
    with open(path) as f:
        return json.load(f)


def get_sql_connection(config: dict) -> pyodbc.Connection:
    """
    Build a pyodbc connection retrieving the SQL admin password from Key Vault.
    This is for local Python script execution only. In ADF, the pipeline
    uses Managed Identity and never touches a password.
    """
    credential = DefaultAzureCredential()
    kv_client = SecretClient(
        vault_url=config["keyvault_url"],
        credential=credential
    )
    # Retrieve password from Key Vault — never hardcoded or in .env
    password = kv_client.get_secret("sql-admin-password").value

    conn_str = (
        f"DRIVER={{ODBC Driver 18 for SQL Server}};"
        f"SERVER={config['sql_server']};"
        f"DATABASE={config['sql_database']};"
        f"UID=sqladmin;"
        f"PWD={password};"
        f"Encrypt=yes;TrustServerCertificate=no;"
    )
    return pyodbc.connect(conn_str)


def seed_coa_mapping(cursor: pyodbc.Cursor) -> int:
    """
    Insert Chart of Accounts rows into gold.tbl_coa_mapping.
    Truncates first to make the script idempotent — safe to re-run.
    """
    cursor.execute("DELETE FROM gold.tbl_coa_mapping")

    rows = [
        (
            acct,
            info["name"],
            info["category"],
            info["normal_balance"],
            1 if info.get("is_intercompany") else 0
        )
        for acct, info in CHART_OF_ACCOUNTS.items()
    ]

    cursor.executemany(
        """
        INSERT INTO gold.tbl_coa_mapping
            (gl_account, account_name, account_category, normal_balance, is_intercompany)
        VALUES (?, ?, ?, ?, ?)
        """,
        rows
    )
    return len(rows)


def seed_entity_mapping(cursor: pyodbc.Cursor) -> int:
    """Insert company code to entity name mapping rows."""
    cursor.execute("DELETE FROM gold.tbl_entity_mapping")

    rows = [
        (code, info["name"], info["province"], 1 if info["is_holdco"] else 0)
        for code, info in COMPANY_CODES.items()
    ]

    cursor.executemany(
        """
        INSERT INTO gold.tbl_entity_mapping
            (entity_code, entity_name, province_code, is_holdco)
        VALUES (?, ?, ?, ?)
        """,
        rows
    )
    return len(rows)


def seed_fx_rates(cursor: pyodbc.Cursor) -> int:
    """
    Seed gold.tbl_fx_rates with synthetic USD/CAD and EUR/CAD daily rates
    covering the 16-month data range (Apr 2024 through Jul 2025).

    USD/CAD modelled on Bank of Canada V37426 historical range: 1.34 to 1.39.
    EUR/CAD modelled on approximate range: 1.44 to 1.52.
    CAD/CAD is always 1.0 (identity rate for all domestic transactions).

    A random-walk model is used so consecutive daily rates are correlated
    and do not jump unrealistically — the same method used in the GL
    generator's FX exposure modelling.
    """
    cursor.execute("DELETE FROM gold.tbl_fx_rates")

    rng = random.Random(42)   # Same seed as the data generator for consistency
    start = date(2024, 4, 1)
    end   = date(2025, 7, 31)
    rows  = []

    usd_cad = Decimal("1.3650")
    eur_cad = Decimal("1.4750")

    current = start
    while current <= end:
        # Small daily random walk — correlated day-to-day movement
        delta_usd = Decimal(str(round(rng.uniform(-0.003, 0.003), 4)))
        delta_eur = Decimal(str(round(rng.uniform(-0.004, 0.004), 4)))

        usd_cad = max(Decimal("1.3400"),
                      min(Decimal("1.3900"), usd_cad + delta_usd))
        eur_cad = max(Decimal("1.4400"),
                      min(Decimal("1.5200"), eur_cad + delta_eur))

        rows.append((current.isoformat(), "USD", "CAD",
                     str(usd_cad.quantize(Decimal("0.000001"))),
                     "BankOfCanada_Synthetic"))
        rows.append((current.isoformat(), "EUR", "CAD",
                     str(eur_cad.quantize(Decimal("0.000001"))),
                     "BankOfCanada_Synthetic"))
        # Identity rate — always needed; CAD source transactions use rate=1
        rows.append((current.isoformat(), "CAD", "CAD",
                     "1.000000", "Identity"))

        current += timedelta(days=1)

    cursor.executemany(
        """
        INSERT INTO gold.tbl_fx_rates
            (rate_date, from_currency, to_currency, rate, source)
        VALUES (?, ?, ?, ?, ?)
        """,
        rows
    )
    return len(rows)


def seed_budget(cursor: pyodbc.Cursor) -> int:
    """
    Distribute annual budget amounts evenly across 12 fiscal periods
    and insert into gold.tbl_budget.

    MONAT-to-calendar-period conversion uses the same April fiscal year
    start convention as the data generator.
    """
    cursor.execute("DELETE FROM gold.tbl_budget")

    def monat_to_calendar_period(gjahr: int, monat: int) -> str:
        """Convert SAP GJAHR + MONAT to calendar YYYY-MM string."""
        if monat <= 9:
            return f"{gjahr}-{monat + 3:02d}"      # Apr(1)→04 ... Dec(9)→12
        else:
            return f"{gjahr + 1}-{monat - 9:02d}"  # Jan(10)→01 ... Mar(12)→03

    rows = []
    for (entity_code, category, gjahr), annual_amount in ANNUAL_BUDGET.items():
        monthly = annual_amount / 12
        for monat in range(1, 13):
            period = monat_to_calendar_period(gjahr, monat)
            rows.append((
                entity_code,
                category,
                gjahr,
                period,
                f"{monthly:.4f}"
            ))

    cursor.executemany(
        """
        INSERT INTO gold.tbl_budget
            (entity_code, account_category, fiscal_year, fiscal_period, budget_amount_cad)
        VALUES (?, ?, ?, ?, ?)
        """,
        rows
    )
    return len(rows)


def main():
    config = load_config()

    print("=" * 55)
    print("  Seeding Gold Reference Tables")
    print("=" * 55)

    conn = get_sql_connection(config)
    conn.autocommit = False
    cursor = conn.cursor()

    try:
        print("\n[1/4] Seeding gold.tbl_coa_mapping...")
        n = seed_coa_mapping(cursor)
        print(f"      {n} GL accounts inserted")

        print("\n[2/4] Seeding gold.tbl_entity_mapping...")
        n = seed_entity_mapping(cursor)
        print(f"      {n} entities inserted")

        print("\n[3/4] Seeding gold.tbl_fx_rates...")
        n = seed_fx_rates(cursor)
        print(f"      {n} daily FX rate rows inserted")

        print("\n[4/4] Seeding gold.tbl_budget...")
        n = seed_budget(cursor)
        print(f"      {n} budget period rows inserted")

        conn.commit()
        print("\n  All reference tables seeded and committed")

    except Exception as e:
        conn.rollback()
        print(f"\n  Error during seeding — transaction rolled back: {e}")
        raise
    finally:
        cursor.close()
        conn.close()

    print("\n" + "=" * 55)
    print("  Next step: Module 3 — Mapping Data Flow")
    print("=" * 55)


if __name__ == "__main__":
    main()