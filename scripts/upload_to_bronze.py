"""
upload_to_bronze.py
Uploads the generated synthetic SAP XML files to ADLS Gen2
bronze/sap/ maintaining the partition structure.

Authenticates using DefaultAzureCredential (your az login session).
No storage keys are used in this script.
"""

import json
import sys
from pathlib import Path
from azure.identity import DefaultAzureCredential
from azure.storage.filedatalake import DataLakeServiceClient


def load_config(path: str = ".env") -> dict:
    with open(path) as f:
        return json.load(f)


def upload_directory(
    adls_client: DataLakeServiceClient,
    container: str,
    local_dir: Path,
    remote_prefix: str
) -> int:
    """
    Recursively upload all files from local_dir to ADLS container
    under remote_prefix, preserving the directory structure.

    Returns the number of files uploaded.
    """
    fs_client = adls_client.get_file_system_client(container)
    uploaded = 0

    for local_file in sorted(local_dir.rglob("*.xml")):
        # Compute the relative path from local_dir to build the remote path
        relative = local_file.relative_to(local_dir)
        remote_path = f"{remote_prefix}/{relative}".replace("\\", "/")

        # Create directory path in ADLS if it does not exist
        dir_path = str(Path(remote_path).parent).replace("\\", "/")
        dir_client = fs_client.get_directory_client(dir_path)
        dir_client.create_directory()   # No-op if already exists

        # Upload the file
        file_client = fs_client.get_file_client(remote_path)
        with open(local_file, "rb") as f:
            data = f.read()
        file_client.upload_data(data, overwrite=True)

        print(f"  ✓ {remote_path}  ({len(data):,} bytes)")
        uploaded += 1

    return uploaded


def main():
    config = load_config()
    credential = DefaultAzureCredential()

    adls_client = DataLakeServiceClient(
        account_url=f"https://{config['adls_account_name']}.dfs.core.windows.net",
        credential=credential
    )

    local_sap_dir = Path("data/synthetic/sap")
    if not local_sap_dir.exists():
        print(f"✗ Local SAP data directory not found: {local_sap_dir}")
        print("  Run generate_sap_data.py first.")
        sys.exit(1)

    print("=" * 60)
    print("  Uploading SAP synthetic data to ADLS bronze/")
    print("=" * 60)

    # Upload GL, AR, and AP subdirectories
    total = 0
    for subdir in ["gl", "ar", "ap"]:
        local_subdir = local_sap_dir / subdir
        if local_subdir.exists():
            print(f"\nUploading {subdir.upper()} files...")
            count = upload_directory(
                adls_client=adls_client,
                container=config["adls_bronze_container"],
                local_dir=local_subdir,
                remote_prefix=f"sap/{subdir}"
            )
            total += count
            print(f"  {count} {subdir.upper()} files uploaded")
        else:
            print(f"\n  Skipping {subdir}/ — directory not found")

    print(f"\n{'='*60}")
    print(f"  Upload complete: {total} files → bronze/sap/")
    print(f"  Verify in Azure Portal: Storage Account → Containers → bronze")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()