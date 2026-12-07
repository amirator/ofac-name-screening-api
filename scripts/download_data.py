"""Download the OFAC SDN files and the two negative name sets, and write data/raw/MANIFEST.json.

Usage: python scripts/download_data.py [--out data/raw]
The manifest records the download time (UTC and Asia/Riyadh), each final URL path (OFAC
redirects to a dated folder in its Sanctions List Service bucket), sizes and SHA-256 hashes.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlparse

import httpx

OFAC = "https://www.treasury.gov/ofac/downloads/{name}.csv"
SOURCES = {
    "sdn.csv": OFAC.format(name="sdn"),
    "alt.csv": OFAC.format(name="alt"),
    "add.csv": OFAC.format(name="add"),
    "fulton_vendor_names.json": (
        "https://data.fultoncountyga.gov/resource/mxhc-krcg.json"
        "?$select=vendor_legal_name,count(*)&$group=vendor_legal_name&$limit=100000"
    ),
    "legislators-current.csv": "https://unitedstates.github.io/congress-legislators/legislators-current.csv",
    "legislators-historical.csv": "https://unitedstates.github.io/congress-legislators/legislators-historical.csv",
}
LICENCES = {
    "sdn.csv": "US Treasury OFAC publication (US government work)",
    "alt.csv": "US Treasury OFAC publication (US government work)",
    "add.csv": "US Treasury OFAC publication (US government work)",
    "fulton_vendor_names.json": "Fulton County GA open data, CC BY 4.0",
    "legislators-current.csv": "unitedstates/congress-legislators, CC0 1.0",
    "legislators-historical.csv": "unitedstates/congress-legislators, CC0 1.0",
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/raw")
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    files = {}
    with httpx.Client(follow_redirects=True, timeout=120) as client:
        for name, url in SOURCES.items():
            r = client.get(url)
            r.raise_for_status()
            (out / name).write_bytes(r.content)
            final_path = urlparse(str(r.url)).path
            folder_date = re.search(r"/(\d{4}-\d{2}-\d{2})/", final_path)
            files[name] = {
                "url": url,
                "final_url_path": final_path,
                "ofac_folder_date": folder_date.group(1) if folder_date else None,
                "bytes": len(r.content),
                "sha256": hashlib.sha256(r.content).hexdigest(),
                "licence": LICENCES[name],
            }
            print(f"{name}: {len(r.content):,} bytes")
    manifest = {
        "downloaded_at_utc": now.isoformat(timespec="seconds"),
        "downloaded_at_riyadh": now.astimezone(dt.timezone(dt.timedelta(hours=3))).isoformat(timespec="seconds"),
        "files": files,
    }
    (out / "MANIFEST.json").write_text(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
