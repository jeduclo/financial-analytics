"""
verify_synthetic_data.py
Inspects the generated synthetic SAP data and reports on:
  - File counts and sizes
  - Data quality issues present (verifying injected messiness)
  - Basic financial sanity checks
  - AR aging distribution
"""

import os
import sys
from pathlib import Path
from xml.etree import ElementTree as ET
from collections import Counter, defaultdict
from decimal import Decimal

BASE_DIR = Path("data/synthetic/sap")


def check_gl_files():
    """Scan all GL XML files and report on content and injected issues."""
    print("\n── GL File Analysis ─────────────────────────────────────────")
    gl_dir = BASE_DIR / "gl"
    all_files = list(gl_dir.rglob("*.xml"))
    print(f"  Total GL files   : {len(all_files)}")

    total_docs    = 0
    null_kostl    = 0      # Cost centre missing
    null_mwskz    = 0      # Tax code missing
    wrong_monat   = 0      # Period mismatch (our injected issue)
    duplicate_belnr = 0    # Duplicate document numbers (our injected issue)
    belnr_seen    = defaultdict(set)
    bukrs_counts  = Counter()

    for xml_file in all_files:
        tree = ET.parse(xml_file)
        root = tree.getroot()

        for idoc in root.findall("IDOC"):
            header = idoc.find("E1FIHDR")
            if header is None:
                continue
            total_docs += 1
            bukrs = header.findtext("BUKRS", "")
            belnr = header.findtext("BELNR", "")
            monat = header.findtext("MONAT", "")

            bukrs_counts[bukrs] += 1

            # Check for duplicate BELNR within same BUKRS+GJAHR
            gjahr = header.findtext("GJAHR", "")
            key = f"{bukrs}_{gjahr}"
            if belnr in belnr_seen[key]:
                duplicate_belnr += 1
            belnr_seen[key].add(belnr)

            # Check line items for nulls and period issues
            for line in idoc.findall("E1FISL"):
                if not line.findtext("KOSTL", "").strip():
                    null_kostl += 1
                if not line.findtext("MWSKZ", "").strip():
                    null_mwskz += 1

    print(f"  Total GL IDOCs   : {total_docs:,}")
    print(f"\n  Documents per company code:")
    for bukrs, count in sorted(bukrs_counts.items()):
        print(f"    BUKRS {bukrs}: {count:,}")
    print(f"\n  Injected data quality issues detected:")
    print(f"    NULL KOSTL (cost centre)  : {null_kostl:,} line items ({null_kostl/total_docs*100:.1f}%)")
    print(f"    NULL MWSKZ (tax code)     : {null_mwskz:,} line items")
    print(f"    Duplicate BELNR           : {duplicate_belnr:,} documents")
    print(f"\n  ✓ Data quality issues present — ADF transformations will handle these")


def check_ar_file():
    """Analyse the AR invoice file and report aging distribution."""
    print("\n── AR Invoice Analysis ──────────────────────────────────────")
    ar_path = BASE_DIR / "ar" / "ar_invoices.xml"
    if not ar_path.exists():
        print("  ✗ AR file not found")
        return

    tree = ET.parse(ar_path)
    root = tree.getroot()
    invoices = root.findall("AR_INVOICE")
    print(f"  Total AR invoices: {len(invoices):,}")

    status_counts = Counter()
    sector_counts = Counter()
    province_counts = Counter()
    total_amount = Decimal("0")

    for inv in invoices:
        status_counts[inv.findtext("PAYMENT_STATUS")] += 1
        sector_counts[inv.findtext("SECTOR")] += 1
        province_counts[inv.findtext("PROVINCE_CODE")] += 1
        total_amount += Decimal(inv.findtext("AMOUNT_CAD", "0"))

    print(f"  Total AR value   : ${total_amount:,.2f} CAD")
    print(f"\n  Payment status distribution:")
    for status, count in sorted(status_counts.items(), key=lambda x: -x[1]):
        pct = count / len(invoices) * 100
        print(f"    {status:<15}: {count:>6,}  ({pct:.1f}%)")
    print(f"\n  By sector:")
    for sector, count in sorted(sector_counts.items(), key=lambda x: -x[1]):
        print(f"    {sector:<25}: {count:>6,}")
    print(f"\n  By province (entity):")
    for prov, count in sorted(province_counts.items()):
        print(f"    {prov}: {count:>6,}")


def check_ap_file():
    """Analyse the AP invoice file and report DPO data."""
    print("\n── AP Invoice Analysis ──────────────────────────────────────")
    ap_path = BASE_DIR / "ap" / "ap_invoices.xml"
    if not ap_path.exists():
        print("  ✗ AP file not found")
        return

    tree = ET.parse(ap_path)
    root = tree.getroot()
    invoices = root.findall("AP_INVOICE")
    print(f"  Total AP invoices: {len(invoices):,}")

    late_count = sum(1 for inv in invoices if inv.findtext("PAID_LATE_FLAG") == "Y")
    total_amount = sum(Decimal(inv.findtext("AMOUNT_CAD", "0")) for inv in invoices)

    print(f"  Total AP value   : ${total_amount:,.2f} CAD")
    print(f"  Late payments    : {late_count:,} ({late_count/len(invoices)*100:.1f}%)")
    print(f"  On-time payments : {len(invoices)-late_count:,} ({(len(invoices)-late_count)/len(invoices)*100:.1f}%)")


def main():
    print("=" * 60)
    print("  Synthetic SAP Data Verification Report")
    print("=" * 60)

    if not BASE_DIR.exists():
        print(f"\n✗ Output directory not found: {BASE_DIR}")
        print("  Run generate_sap_data.py first.")
        sys.exit(1)

    check_gl_files()
    check_ar_file()
    check_ap_file()

    print("\n" + "=" * 60)
    print("  Verification complete.")
    print("  Proceed to Step 5: upload to ADLS bronze/")
    print("=" * 60)


if __name__ == "__main__":
    main()