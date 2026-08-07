"""
flatten_gl_xml_to_parquet.py
Reads SAP GL IDOC XML files from ADLS bronze/sap/gl/,
flattens E1FIHDR + E1FISL into one row per line item,
and writes Parquet to bronze/sap/gl_flat/.

Run once before triggering the ADF pipeline.
Authenticates via DefaultAzureCredential (az login session).
"""

import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import io

from azure.identity import DefaultAzureCredential
from azure.storage.filedatalake import DataLakeServiceClient


def load_config(path=".env"):
    with open(path) as f:
        return json.load(f)


def get_adls_client(config):
    credential = DefaultAzureCredential()
    return DataLakeServiceClient(
        account_url=f"https://{config['adls_account_name']}.dfs.core.windows.net",
        credential=credential
    )


def list_gl_files(adls_client, container):
    """List all XML files under bronze/sap/gl/"""
    fs = adls_client.get_file_system_client(container)
    paths = fs.get_paths(path="sap/gl", recursive=True)
    return [p.name for p in paths if p.name.endswith(".xml")]


def download_file(adls_client, container, path):
    """Download a file from ADLS and return its content as bytes."""
    fs = adls_client.get_file_system_client(container)
    file_client = fs.get_file_client(path)
    download = file_client.download_file()
    return download.readall()


def flatten_idoc_xml(xml_bytes, source_file):
    """
    Parse a single IDOC_BUNDLE XML file and return a list of flat dicts,
    one per E1FISL line item, with E1FIHDR header fields copied down.
    """
    root = ET.fromstring(xml_bytes)
    rows = []

    for idoc in root.findall("IDOC"):
        header = idoc.find("E1FIHDR")
        if header is None:
            continue

        # Extract all header fields
        hdr = {child.tag: (child.text or "").strip() for child in header}

        for line in idoc.findall("E1FISL"):
            # Extract all line item fields
            lin = {child.tag: (child.text or "").strip() for child in line}

            rows.append({
                # Header fields
                "BUKRS":  hdr.get("BUKRS", ""),
                "GJAHR":  hdr.get("GJAHR", ""),
                "BELNR":  hdr.get("BELNR", ""),
                "BLDAT":  hdr.get("BLDAT", ""),
                "BUDAT":  hdr.get("BUDAT", ""),
                "MONAT":  hdr.get("MONAT", ""),
                "WAERS_HDR": hdr.get("WAERS", ""),
                # Line item fields
                "BUZEI":   lin.get("BUZEI", ""),
                "BSCHL":   lin.get("BSCHL", ""),
                "HKONT":   lin.get("HKONT", ""),
                "KOSTL":   lin.get("KOSTL", ""),
                "WRBTR":   lin.get("WRBTR", ""),
                "WAERS":   lin.get("WAERS", ""),
                "MWSKZ":   lin.get("MWSKZ", ""),
                "PRCTR":   lin.get("PRCTR", ""),
                "SEGMENT": lin.get("SEGMENT", ""),
                # Metadata
                "source_file": source_file,
            })

    return rows


def upload_parquet(adls_client, container, remote_path, df):
    """Write a DataFrame to ADLS as Parquet."""
    table = pa.Table.from_pandas(df, preserve_index=False)
    buf = io.BytesIO()
    pq.write_table(table, buf, compression="snappy")
    buf.seek(0)

    fs = adls_client.get_file_system_client(container)

    # Create directory
    dir_path = str(Path(remote_path).parent).replace("\\", "/")
    fs.get_directory_client(dir_path).create_directory()

    # Upload
    file_client = fs.get_file_client(remote_path)
    file_client.upload_data(buf.read(), overwrite=True)


def main():
    config = load_config()
    container = config["adls_bronze_container"]
    adls_client = get_adls_client(config)

    print("=" * 60)
    print("  SAP GL XML → Flat Parquet")
    print("=" * 60)

    print("\nListing GL XML files in ADLS...")
    gl_files = list_gl_files(adls_client, container)
    print(f"  Found {len(gl_files)} files")

    all_rows = []
    for i, file_path in enumerate(sorted(gl_files), 1):
        print(f"  [{i:02d}/{len(gl_files)}] Processing {file_path}...")
        xml_bytes = download_file(adls_client, container, file_path)
        rows = flatten_idoc_xml(xml_bytes, file_path)
        all_rows.extend(rows)

    print(f"\n  Total rows extracted: {len(all_rows):,}")

    # Build DataFrame
    df = pd.DataFrame(all_rows)

    # Ensure all columns are strings (ADF reads them cleanly)
    for col in df.columns:
        df[col] = df[col].astype(str)

    print(f"  Columns: {list(df.columns)}")
    print(f"  Shape: {df.shape}")

    # Upload as a single Parquet file
    remote_path = "sap/gl_flat/gl_all_flat.parquet"
    print(f"\n  Uploading to bronze/{remote_path}...")
    upload_parquet(adls_client, container, remote_path, df)

    print(f"\n{'='*60}")
    print(f"  Done — {len(all_rows):,} rows written to bronze/{remote_path}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()