"""Cut two small, real excerpts of the downloaded OFAC files for the tests (no network in CI).

sdn_a = the first 300 SDN entries, sdn_b = the next 300, each with their alt.csv and add.csv rows.
The test suite swaps between them to check that a reload never serves a half-loaded list.
"""
from __future__ import annotations

import csv
import io
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "fixtures"


def rows(name: str) -> list[list[str]]:
    text = (RAW / name).read_bytes().decode("latin-1").replace("\x1a", "")
    return [r for r in csv.reader(io.StringIO(text)) if r and r[0].strip()]


def write(path: Path, data: list[list[str]]) -> None:
    buf = io.StringIO()
    csv.writer(buf, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n").writerows(data)
    path.write_bytes(buf.getvalue().encode("latin-1"))


def main() -> None:
    sdn, alt, add = rows("sdn.csv"), rows("alt.csv"), rows("add.csv")
    manifest = json.loads((RAW / "MANIFEST.json").read_text())
    for label, sl in (("sdn_a", slice(0, 300)), ("sdn_b", slice(300, 600))):
        d = OUT / label
        d.mkdir(parents=True, exist_ok=True)
        part = sdn[sl]
        ents = {r[0] for r in part}
        write(d / "sdn.csv", part)
        write(d / "alt.csv", [r for r in alt if r[0] in ents])
        write(d / "add.csv", [r for r in add if r[0] in ents])
        (d / "MANIFEST.json").write_text(json.dumps({
            "note": f"Excerpt ({label}) of the OFAC files downloaded {manifest['downloaded_at_utc']} UTC",
            "downloaded_at_utc": manifest["downloaded_at_utc"],
            "files": {"sdn.csv": {"ofac_folder_date": manifest["files"]["sdn.csv"]["ofac_folder_date"]}}}, indent=2))
    shutil.copy(ROOT / "reports" / "thresholds.json", OUT / "thresholds.json")
    print("fixtures written")


if __name__ == "__main__":
    main()
