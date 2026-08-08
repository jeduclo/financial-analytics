"""
flatten_ap_xml_to_parquet.py
Reads ap_invoices.xml from bronze/sap/ap/,
flattens AP_INVOICE elements into one row per invoice,
and writes Parquet to bronze/sap/ap_flat/ap_all_flat.parquet.
"""

import json
import io
from pathlib import Path
from xml.etree import ElementTree as ET
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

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


def download_file(adls_client, container, path):
    fs = adls_client.get_file_system_client(container)
    file_client = fs.get_file_client(path)
    return file_client.download_file().readall()


def flatten_ap_xml(xml_bytes):
    root = ET.fromstring(xml_bytes)
    rows = []
    for inv in root.findall("AP_INVOICE"):
        rows.append({child.tag: (child.text or "").strip() for child in inv})
    return rows


def upload_parquet(adls_client, container, remote_path, df):
    table = pa.Table.from_pandas(df, preserve_index=False)
    buf = io.BytesIO()
    pq.write_table(table, buf, compression="snappy")
    buf.seek(0)

    fs = adls_client.get_file_system_client(container)
    dir_path = str(Path(remote_path).parent).replace("\\", "/")
    fs.get_directory_client(dir_path).create_directory()

    file_client = fs.get_file_client(remote_path)
    file_client.upload_data(buf.read(), overwrite=True)


def main():
    config = load_config()
    container = config["adls_bronze_container"]
    adls_client = get_adls_client(config)

    print("=" * 60)
    print("  SAP AP XML → Flat Parquet")
    print("=" * 60)

    print("\nDownloading ap_invoices.xml...")
    xml_bytes = download_file(adls_client, container, "sap/ap/ap_invoices.xml")

    print("Flattening AP_INVOICE elements...")
    rows = flatten_ap_xml(xml_bytes)
    print(f"  Total rows: {len(rows):,}")

    df = pd.DataFrame(rows)
    for col in df.columns:
        df[col] = df[col].astype(str)

    print(f"  Columns: {list(df.columns)}")

    remote_path = "sap/ap_flat/ap_all_flat.parquet"
    print(f"\nUploading to bronze/{remote_path}...")
    upload_parquet(adls_client, container, remote_path, df)

    print(f"\n{'='*60}")
    print(f"  Done — {len(rows):,} rows → bronze/{remote_path}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()