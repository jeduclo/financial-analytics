"""
generate_sap_data.py
====================
Generates synthetic SAP S/4HANA IDOC XML data for the Azure Financial
Analytics course. Produces three datasets:

  1. GL (General Ledger) — ~120,000 line items across 16 fiscal periods
  2. AR (Accounts Receivable) — ~18,000 invoice records
  3. AP (Accounts Payable)   — ~15,000 invoice records

All data covers FY2024-25 (Apr 2024 – Mar 2025) and partial FY2025-26
(Apr 2025 – Jul 2025, representing data available as of August 2026).

Usage:
    python scripts/generate_sap_data.py --output data/synthetic/sap/ --seed 42

Arguments:
    --output    Output directory for generated XML files
    --seed      Random seed for reproducibility (default: 42)
    --gl-rows   Total GL line items to generate (default: 120000)
    --ar-rows   Total AR invoices to generate (default: 18000)
    --ap-rows   Total AP invoices to generate (default: 15000)
"""

import argparse
import json
import os
import random
import sys
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, ElementTree, indent
import xml.etree.ElementTree as ET

from faker import Faker

# Add project root to path so we can import master_data
sys.path.insert(0, str(Path(__file__).parent.parent))
from config.master_data import (
    COMPANY_CODES, CHART_OF_ACCOUNTS, COST_CENTRES, TAX_CODES, ANNUAL_BUDGET
)

# ── Faker setup ───────────────────────────────────────────────────────────────
# en_CA locale gives Canadian company names, addresses, postal codes
fake = Faker("en_CA")


# ── Helper: Fiscal Period Utilities ──────────────────────────────────────────

def fiscal_periods(start_gjahr: int, start_monat: int,
                   end_gjahr: int, end_monat: int) -> list[tuple[int, int]]:
    """
    Generate a list of (GJAHR, MONAT) tuples covering a date range.

    SAP fiscal periods for an April-start fiscal year:
      MONAT 01 = April of GJAHR
      MONAT 12 = March of GJAHR+1

    Example: fiscal_periods(2024, 1, 2025, 4) returns periods from
    Apr 2024 through Jul 2025 inclusive.
    """
    periods = []
    gjahr, monat = start_gjahr, start_monat
    while (gjahr, monat) <= (end_gjahr, end_monat):
        periods.append((gjahr, monat))
        monat += 1
        if monat > 12:
            monat = 1
            gjahr += 1
    return periods


def monat_to_calendar(gjahr: int, monat: int) -> tuple[int, int]:
    """
    Convert SAP (GJAHR, MONAT) to (calendar_year, calendar_month).

    For April fiscal year start:
      MONAT 01 (Apr) → calendar month 4,  year = GJAHR
      MONAT 09 (Dec) → calendar month 12, year = GJAHR
      MONAT 10 (Jan) → calendar month 1,  year = GJAHR + 1
      MONAT 12 (Mar) → calendar month 3,  year = GJAHR + 1
    """
    if monat <= 9:
        return gjahr, monat + 3          # Apr(1)→4, May(2)→5, ... Dec(9)→12
    else:
        return gjahr + 1, monat - 9      # Jan(10)→1, Feb(11)→2, Mar(12)→3


def random_date_in_period(gjahr: int, monat: int) -> date:
    """Return a random posting date within the given fiscal period."""
    cal_year, cal_month = monat_to_calendar(gjahr, monat)
    # Find the first and last day of the calendar month
    first_day = date(cal_year, cal_month, 1)
    if cal_month == 12:
        last_day = date(cal_year + 1, 1, 1) - timedelta(days=1)
    else:
        last_day = date(cal_year, cal_month + 1, 1) - timedelta(days=1)
    delta = (last_day - first_day).days
    return first_day + timedelta(days=random.randint(0, delta))


def format_date(d: date) -> str:
    """Format a date as SAP's YYYYMMDD string."""
    return d.strftime("%Y%m%d")


# ── Helper: Seasonal Revenue Multiplier ───────────────────────────────────────

def seasonal_multiplier(gjahr: int, monat: int) -> float:
    """
    Apply a realistic seasonal pattern to revenue amounts.

    Canadian B2B pattern:
      - Q4 (Jan–Mar, MONAT 10-12): strong — year-end budget flush, contract renewals
      - Q1 (Apr–May, MONAT 01-02): slowest — new fiscal year, budget approvals pending
      - Q2–Q3 (Jun–Dec):           steady growth through the year
    """
    pattern = {
        1: 0.72,   # April — slowest
        2: 0.78,   # May
        3: 0.85,   # June
        4: 0.90,   # July
        5: 0.92,   # August
        6: 0.95,   # September
        7: 1.00,   # October — baseline
        8: 1.02,   # November
        9: 1.08,   # December — pre-year-end push
        10: 1.15,  # January — Q4 strong
        11: 1.18,  # February
        12: 1.22,  # March — strongest (fiscal year-end)
    }
    base = pattern[monat]
    # Add slight YoY growth: FY2025-26 is ~9% stronger than FY2024-25
    yoy_growth = 1.0 if gjahr == 2024 else 1.09
    return base * yoy_growth


# ── Helper: Injected Data Quality Issues ──────────────────────────────────────

def maybe_null(value: str, null_rate: float = 0.03) -> str:
    """
    Randomly return an empty string instead of the value.
    Simulates missing data in real SAP exports (e.g., cost centre not assigned,
    tax code missing on intercompany lines).
    null_rate: probability of returning empty string (default 3%)
    """
    return "" if random.random() < null_rate else value


def slightly_wrong_monat(monat: int) -> str:
    """
    Occasionally return a fiscal period label that is off by one month.
    This simulates the period-end posting issue where SAP allows posting
    to a period that has technically closed (retroactive adjustments).
    Affects ~2% of documents.
    """
    if random.random() < 0.02:
        # Period is one ahead or behind — a deliberate data quality issue
        # learners must handle in the Mapping Data Flow
        offset = random.choice([-1, 1])
        wrong = monat + offset
        if wrong < 1:
            wrong = 12
        elif wrong > 12:
            wrong = 1
        return str(wrong).zfill(2)
    return str(monat).zfill(2)


def duplicate_belnr(belnr: str) -> str:
    """
    Occasionally return the same document number as a previous one.
    In SAP, BELNR is unique within BUKRS+GJAHR, but across company codes
    the same number can legitimately appear. This tests whether the ADF
    pipeline correctly deduplicates on the compound key BUKRS+GJAHR+BELNR.
    Affects ~1% of documents.
    """
    if random.random() < 0.01:
        # Return a low document number that has almost certainly been used
        return str(random.randint(4900000001, 4900000050)).zfill(10)
    return belnr


# ── GL Generation ─────────────────────────────────────────────────────────────

def generate_gl_document(
    bukrs: str,
    gjahr: int,
    monat: int,
    doc_number: int,
    rng: random.Random
) -> Element:
    """
    Generate a single SAP GL IDOC document with 2–6 line items.

    Each document contains:
      - One E1FIHDR header segment (document-level metadata)
      - Two or more E1FISL line items (always balanced: debits = credits)

    The double-entry requirement (debits = credits) is enforced here
    because real SAP will never export an unbalanced document.
    The ADF pipeline can use this property as a data quality check.
    """
    company = COMPANY_CODES[bukrs]
    province = company["province"]
    tax_code_info = TAX_CODES[province]

    # Pick a random posting date within this fiscal period
    posting_date = random_date_in_period(gjahr, monat)
    # Document date is usually the same as posting date, but can be earlier
    doc_date = posting_date - timedelta(days=rng.randint(0, 5))

    # Pick 1–3 debit accounts from OpEx/CapEx/COGS
    debit_accounts = [
        acct for acct, info in CHART_OF_ACCOUNTS.items()
        if info["normal_balance"] == "debit" and info["category"] in ("OpEx", "COGS", "CapEx")
    ]
    credit_accounts = [
        acct for acct, info in CHART_OF_ACCOUNTS.items()
        if info["normal_balance"] == "credit" and info["category"] in ("Revenue",)
    ]

    # For revenue documents: credit revenue, debit AR
    doc_type = rng.choice(["revenue", "expense", "intercompany"])

    # ── IDOC envelope ────────────────────────────────────────────────────────
    idoc = Element("IDOC", BEGIN="1")

    # Control record
    control = SubElement(idoc, "EDI_DC40")
    SubElement(control, "TABNAM").text  = "EDI_DC40"
    SubElement(control, "MANDT").text   = "100"
    SubElement(control, "DOCNUM").text  = str(doc_number).zfill(16)
    SubElement(control, "DIRECT").text  = "2"
    SubElement(control, "IDOCTYP").text = "FIDCCP02"
    SubElement(control, "MESTYP").text  = "FIDCC2"

    # Header segment
    header = SubElement(idoc, "E1FIHDR")
    SubElement(header, "BUKRS").text   = bukrs
    SubElement(header, "GJAHR").text   = str(gjahr)
    belnr = duplicate_belnr(str(4900000000 + doc_number).zfill(10))
    SubElement(header, "BELNR").text   = belnr
    SubElement(header, "BLDAT").text   = format_date(doc_date)
    SubElement(header, "BUDAT").text   = format_date(posting_date)
    # Inject the "slightly wrong period" issue ~2% of the time
    SubElement(header, "MONAT").text   = slightly_wrong_monat(monat)
    SubElement(header, "WAERS").text   = company["currency"]
    SubElement(header, "BKTXT").text   = fake.sentence(nb_words=5)

    # ── Line items ────────────────────────────────────────────────────────────
    # Pick cost centre from this company code's cost centres
    cc_options = [k for k, v in COST_CENTRES.items() if v["bukrs"] == bukrs]
    cost_centre = rng.choice(cc_options) if cc_options else ""

    # IT cost centre runs 12% over budget in Q3 FY2025 (GJAHR=2024, MONAT 07-09)
    # We implement this by inflating IT OpEx amounts during that period
    it_overrun_active = (
        gjahr == 2024 and monat in (7, 8, 9) and
        cost_centre.startswith("IT")
    )

    # Determine base amount for this document
    annual_budget = ANNUAL_BUDGET.get((bukrs, "OpEx", gjahr), 3_000_000)
    # Monthly budget divided by average docs per month
    base_amount = Decimal(str(annual_budget / 12 / 30)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    # Apply seasonal multiplier
    multiplier = seasonal_multiplier(gjahr, monat)
    amount = (base_amount * Decimal(str(multiplier)) *
              Decimal(str(rng.uniform(0.3, 2.5)))).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    if it_overrun_active:
        amount = (amount * Decimal("1.12")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    # Build balanced line items (debit + credit)
    line_num = 1

    # Line 1: Debit (expense or AR)
    if doc_type == "revenue":
        debit_account = "120000"   # Accounts Receivable
        credit_account = rng.choice([a for a in credit_accounts])
        posting_key_debit  = "01"  # AR debit
        posting_key_credit = "50"  # Credit
    elif doc_type == "intercompany":
        debit_account  = "660000"  # IC management fee expense
        credit_account = "419000"  # IC management fee revenue
        posting_key_debit  = "40"
        posting_key_credit = "50"
    else:
        debit_account  = rng.choice(debit_accounts)
        credit_account = "211000"  # Accrued liability / AP
        posting_key_debit  = "40"
        posting_key_credit = "50"

    # Debit line
    line1 = SubElement(idoc, "E1FISL")
    SubElement(line1, "BUZEI").text   = str(line_num).zfill(3)
    SubElement(line1, "BSCHL").text   = posting_key_debit
    SubElement(line1, "HKONT").text   = debit_account
    SubElement(line1, "KOSTL").text   = maybe_null(cost_centre, null_rate=0.05)
    SubElement(line1, "WRBTR").text   = str(amount)
    SubElement(line1, "WAERS").text   = company["currency"]
    # Tax code is null on intercompany lines (realistic)
    SubElement(line1, "MWSKZ").text   = (
        "" if doc_type == "intercompany"
        else maybe_null(tax_code_info["code"], null_rate=0.02)
    )
    SubElement(line1, "SGTXT").text   = fake.sentence(nb_words=4)
    SubElement(line1, "PRCTR").text   = f"{province}-{bukrs}"
    SubElement(line1, "SEGMENT").text = rng.choice(["B2B", "B2B", "B2C"])  # B2B weighted 2:1
    line_num += 1

    # Credit line (equal and opposite — double-entry)
    line2 = SubElement(idoc, "E1FISL")
    SubElement(line2, "BUZEI").text   = str(line_num).zfill(3)
    SubElement(line2, "BSCHL").text   = posting_key_credit
    SubElement(line2, "HKONT").text   = credit_account
    SubElement(line2, "KOSTL").text   = maybe_null(cost_centre, null_rate=0.05)
    SubElement(line2, "WRBTR").text   = str(amount)
    SubElement(line2, "WAERS").text   = company["currency"]
    SubElement(line2, "MWSKZ").text   = ""   # Credits rarely carry tax codes in SAP
    SubElement(line2, "SGTXT").text   = fake.sentence(nb_words=4)
    SubElement(line2, "PRCTR").text   = f"{province}-{bukrs}"
    SubElement(line2, "SEGMENT").text = "B2B"

    return idoc


def generate_gl_for_period(
    bukrs: str,
    gjahr: int,
    monat: int,
    docs_per_period: int,
    doc_number_start: int,
    rng: random.Random
) -> list[Element]:
    """Generate all GL documents for a single company code + fiscal period."""
    documents = []
    for i in range(docs_per_period):
        doc = generate_gl_document(
            bukrs=bukrs,
            gjahr=gjahr,
            monat=monat,
            doc_number=doc_number_start + i,
            rng=rng
        )
        documents.append(doc)
    return documents


def write_gl_xml(documents: list[Element], output_path: Path) -> None:
    """
    Write a list of IDOC documents to a single XML file.
    The root element is <IDOC_BUNDLE> — a non-standard wrapper we use
    to group multiple IDOCs in one file. ADF will handle this in the
    Flatten transformation in Module 3.
    """
    root = Element("IDOC_BUNDLE")
    root.set("created_by", "azure-financial-analytics-course")
    root.set("erp_source", "SAP_S4HANA")
    root.set("doc_count", str(len(documents)))
    for doc in documents:
        root.append(doc)
    tree = ElementTree(root)
    indent(tree, space="  ")   # Pretty-print for readability
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tree.write(str(output_path), encoding="utf-8", xml_declaration=True)
    print(f"  Written: {output_path} ({len(documents)} documents)")


# ── AR Generation ─────────────────────────────────────────────────────────────

def generate_ar_invoices(num_invoices: int, rng: random.Random) -> Element:
    """
    Generate synthetic AR invoices.

    Realistic Canadian B2B payment patterns:
      - 60% of invoices paid on time (within terms)
      - 18% paid 1–30 days late
      - 10% paid 31–60 days late
      - 7%  paid 61–90 days late
      - 4%  paid 90+ days late (collection risk)
      - 1.2% written off as bad debt (concentrated in QC Retail)

    Payment terms distribution:
      - Net 30: 50% of customers
      - Net 45: 30% of customers
      - Net 60: 20% of customers

    ECL (Expected Credit Loss) rates by aging bucket follow IFRS 9 simplified approach:
      - Current:  0.5%
      - 1-30d:    2.0%
      - 31-60d:   5.0%
      - 61-90d:  12.0%
      - 90+d:    35.0%
      - Written off: 100%
    """
    root = Element("AR_INVOICE_BUNDLE")
    root.set("erp_source", "SAP_S4HANA")
    root.set("doc_count", str(num_invoices))

    # Generate customer master (300 customers)
    customers = []
    sectors = ["Manufacturing", "Manufacturing", "Retail", "Professional Services",
               "Construction", "Healthcare", "Technology"]
    for i in range(300):
        bukrs = rng.choice(list(COMPANY_CODES.keys()))
        province = COMPANY_CODES[bukrs]["province"]
        sector = rng.choice(sectors)
        payment_terms = rng.choices(
            ["NET30", "NET45", "NET60"], weights=[50, 30, 20]
        )[0]
        customers.append({
            "customer_id": f"CUST{str(i+1).zfill(5)}",
            "name": fake.company(),
            "sector": sector,
            "bukrs": bukrs,
            "province": province,
            "payment_terms": payment_terms,
            # QC Retail customers have higher default risk (matches bad debt pattern)
            "default_risk": "high" if (province == "QC" and sector == "Retail") else "normal",
        })

    # Fiscal periods covered: Apr 2024 through Jul 2025
    periods = fiscal_periods(2024, 1, 2025, 4)
    invoice_num = 9000000001

    for _ in range(num_invoices):
        customer = rng.choice(customers)
        gjahr, monat = rng.choice(periods)
        invoice_date = random_date_in_period(gjahr, monat)

        # Payment terms → due date
        days_terms = {"NET30": 30, "NET45": 45, "NET60": 60}[customer["payment_terms"]]
        due_date = invoice_date + timedelta(days=days_terms)

        # Determine payment status
        if customer["default_risk"] == "high":
            # QC Retail: elevated late payment and write-off rates
            payment_outcome = rng.choices(
                ["on_time", "late_30", "late_60", "late_90", "over_90", "written_off"],
                weights=[35, 20, 15, 12, 10, 8]
            )[0]
        else:
            payment_outcome = rng.choices(
                ["on_time", "late_30", "late_60", "late_90", "over_90", "written_off"],
                weights=[60, 18, 10, 7, 4, 1]
            )[0]

        # ECL rate by aging bucket (IFRS 9 simplified approach)
        ecl_rates = {
            "on_time": 0.005, "late_30": 0.020, "late_60": 0.050,
            "late_90": 0.120, "over_90": 0.350, "written_off": 1.000,
        }

        # Invoice amount: varies by sector
        sector_multipliers = {
            "Manufacturing": (50_000, 500_000),
            "Retail":        (5_000,  80_000),
            "Professional Services": (10_000, 150_000),
            "Construction":  (25_000, 300_000),
            "Healthcare":    (8_000,  120_000),
            "Technology":    (15_000, 250_000),
        }
        lo, hi = sector_multipliers.get(customer["sector"], (5_000, 100_000))
        amount = Decimal(str(rng.uniform(lo, hi))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        # Days Sales Outstanding for this invoice
        dso_actual = days_terms + {
            "on_time": rng.randint(-5, 0),
            "late_30": rng.randint(1, 30),
            "late_60": rng.randint(31, 60),
            "late_90": rng.randint(61, 90),
            "over_90": rng.randint(91, 180),
            "written_off": rng.randint(181, 365),
        }[payment_outcome]

        inv = SubElement(root, "AR_INVOICE")
        SubElement(inv, "INVOICE_ID").text      = str(invoice_num)
        SubElement(inv, "CUSTOMER_ID").text     = customer["customer_id"]
        SubElement(inv, "CUSTOMER_NAME").text   = customer["name"]
        SubElement(inv, "SECTOR").text          = customer["sector"]
        SubElement(inv, "BUKRS").text           = customer["bukrs"]
        SubElement(inv, "PROVINCE_CODE").text   = customer["province"]
        SubElement(inv, "INVOICE_DATE").text    = format_date(invoice_date)
        SubElement(inv, "DUE_DATE").text        = format_date(due_date)
        SubElement(inv, "PAYMENT_TERMS").text   = customer["payment_terms"]
        SubElement(inv, "AMOUNT_CAD").text      = str(amount)
        SubElement(inv, "WAERS").text           = "CAD"
        SubElement(inv, "PAYMENT_STATUS").text  = payment_outcome
        SubElement(inv, "DSO_DAYS").text        = str(dso_actual)
        SubElement(inv, "ECL_RATE").text        = str(ecl_rates[payment_outcome])
        SubElement(inv, "DISPUTE_FLAG").text    = "Y" if rng.random() < 0.04 else "N"
        invoice_num += 1

    return root


# ── AP Generation ─────────────────────────────────────────────────────────────

def generate_ap_invoices(num_invoices: int, rng: random.Random) -> Element:
    """
    Generate synthetic AP invoices.

    Models vendor payment behaviour for the COO DPO dashboard.
    DPO target: 45 days. Actual DPO fluctuates between 38-52 days.
    ~12% of invoices are paid late (past vendor terms) — triggers penalty clauses.
    """
    root = Element("AP_INVOICE_BUNDLE")
    root.set("erp_source", "SAP_S4HANA")
    root.set("doc_count", str(num_invoices))

    # 200 vendors
    vendors = []
    vendor_categories = ["IT Services", "Facilities", "Raw Materials",
                         "Professional Services", "Logistics", "Utilities"]
    for i in range(200):
        bukrs = rng.choice(list(COMPANY_CODES.keys()))
        vendors.append({
            "vendor_id": f"VEND{str(i+1).zfill(5)}",
            "name": fake.company(),
            "category": rng.choice(vendor_categories),
            "bukrs": bukrs,
            "payment_terms": rng.choices(
                ["NET30", "NET45", "NET60"], weights=[60, 25, 15]
            )[0],
        })

    periods = fiscal_periods(2024, 1, 2025, 4)
    ap_num = 5100000001

    for _ in range(num_invoices):
        vendor = rng.choice(vendors)
        gjahr, monat = rng.choice(periods)
        invoice_date = random_date_in_period(gjahr, monat)
        days_terms = {"NET30": 30, "NET45": 45, "NET60": 60}[vendor["payment_terms"]]
        due_date = invoice_date + timedelta(days=days_terms)

        # Payment: mostly on time; occasional strategic late payment
        late = rng.random() < 0.12
        days_paid_after_due = rng.randint(1, 21) if late else rng.randint(-5, 0)

        amount = Decimal(str(rng.uniform(2_000, 150_000))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        ap = SubElement(root, "AP_INVOICE")
        SubElement(ap, "AP_INVOICE_ID").text    = str(ap_num)
        SubElement(ap, "VENDOR_ID").text        = vendor["vendor_id"]
        SubElement(ap, "VENDOR_NAME").text      = vendor["name"]
        SubElement(ap, "VENDOR_CATEGORY").text  = vendor["category"]
        SubElement(ap, "BUKRS").text            = vendor["bukrs"]
        SubElement(ap, "INVOICE_DATE").text     = format_date(invoice_date)
        SubElement(ap, "DUE_DATE").text         = format_date(due_date)
        SubElement(ap, "PAYMENT_TERMS").text    = vendor["payment_terms"]
        SubElement(ap, "AMOUNT_CAD").text       = str(amount)
        SubElement(ap, "DAYS_PAID_AFTER_DUE").text = str(days_paid_after_due)
        SubElement(ap, "PAID_LATE_FLAG").text   = "Y" if late else "N"
        SubElement(ap, "APPROVAL_STATUS").text  = rng.choices(
            ["APPROVED", "APPROVED", "APPROVED", "PENDING", "ON_HOLD"],
            weights=[80, 0, 0, 15, 5]  # simplified
        )[0]
        ap_num += 1

    return root


# ── Main Orchestrator ─────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Generate synthetic SAP S/4HANA data")
    parser.add_argument("--output",   default="data/synthetic/sap/", help="Output directory")
    parser.add_argument("--seed",     type=int, default=42,           help="Random seed")
    parser.add_argument("--gl-rows",  type=int, default=120_000,      help="Total GL line items")
    parser.add_argument("--ar-rows",  type=int, default=18_000,       help="Total AR invoices")
    parser.add_argument("--ap-rows",  type=int, default=15_000,       help="Total AP invoices")
    args = parser.parse_args()

    rng = random.Random(args.seed)
    Faker.seed(args.seed)
    output_base = Path(args.output)

    print("=" * 60)
    print("  SAP S/4HANA Synthetic Data Generator")
    print(f"  Seed: {args.seed} | GL rows: {args.gl_rows:,}")
    print("=" * 60)

    # ── GL Generation ─────────────────────────────────────────────────────────
    print("\n[1/3] Generating GL data...")

    # Define fiscal periods: Apr 2024 – Jul 2025 (16 periods)
    periods = fiscal_periods(2024, 1, 2025, 4)
    company_codes = list(COMPANY_CODES.keys())

    # Distribute GL rows evenly across company codes and periods
    # Weight HoldCo (1000) higher — it has the most volume as the consolidating entity
    bukrs_weights = {"1000": 0.35, "2000": 0.22, "3000": 0.20, "4000": 0.23}
    docs_per_period_per_co = {}
    for bukrs in company_codes:
        total_for_co = int(args.gl_rows * bukrs_weights[bukrs])
        per_period = total_for_co // len(periods)
        docs_per_period_per_co[bukrs] = max(per_period, 1)

    doc_counter = 1
    total_gl_docs = 0

    for gjahr, monat in periods:
        for bukrs in company_codes:
            cal_year, cal_month = monat_to_calendar(gjahr, monat)
            docs = generate_gl_for_period(
                bukrs=bukrs,
                gjahr=gjahr,
                monat=monat,
                docs_per_period=docs_per_period_per_co[bukrs],
                doc_number_start=doc_counter,
                rng=rng
            )
            # Partition path: gl/GJAHR/MONAT/
            out_path = output_base / "gl" / str(gjahr) / str(monat).zfill(2) / \
                       f"gl_{bukrs}_{gjahr}_{str(monat).zfill(2)}.xml"
            write_gl_xml(docs, out_path)
            doc_counter += docs_per_period_per_co[bukrs]
            total_gl_docs += len(docs)

    print(f"\n  GL generation complete: {total_gl_docs:,} documents written")

    # ── AR Generation ─────────────────────────────────────────────────────────
    print("\n[2/3] Generating AR invoice data...")
    ar_root = generate_ar_invoices(args.ar_rows, rng)
    ar_path = output_base / "ar" / "ar_invoices.xml"
    ar_path.parent.mkdir(parents=True, exist_ok=True)
    ar_tree = ElementTree(ar_root)
    indent(ar_tree, space="  ")
    ar_tree.write(str(ar_path), encoding="utf-8", xml_declaration=True)
    print(f"  AR generation complete: {args.ar_rows:,} invoices → {ar_path}")

    # ── AP Generation ─────────────────────────────────────────────────────────
    print("\n[3/3] Generating AP invoice data...")
    ap_root = generate_ap_invoices(args.ap_rows, rng)
    ap_path = output_base / "ap" / "ap_invoices.xml"
    ap_path.parent.mkdir(parents=True, exist_ok=True)
    ap_tree = ElementTree(ap_root)
    indent(ap_tree, space="  ")
    ap_tree.write(str(ap_path), encoding="utf-8", xml_declaration=True)
    print(f"  AP generation complete: {args.ap_rows:,} invoices → {ap_path}")

    # ── Summary ───────────────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("  Generation Summary")
    print("=" * 60)
    print(f"  GL documents : {total_gl_docs:,}")
    print(f"  AR invoices  : {args.ar_rows:,}")
    print(f"  AP invoices  : {args.ap_rows:,}")
    print(f"  Output dir   : {output_base.resolve()}")
    print("\n  Next step: run verify_synthetic_data.py to inspect quality")


if __name__ == "__main__":
    main()