"""Load the OFAC SDN CSV files (sdn.csv, alt.csv, add.csv) into one table of names.

Every alias is kept under the entity number (ent_num) of its SDN entry, so evaluation splits
and match results are always per entity, never per alias.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass, field
from pathlib import Path

from .normalise import normalise

NULL = "-0-"
SDN_TYPES = {"individual": "individual", "vessel": "vessel", "aircraft": "aircraft", "": "entity"}


def _clean(value: str | None) -> str:
    v = (value or "").strip()
    return "" if v == NULL else v


@dataclass(frozen=True)
class NameRecord:
    ent_num: int
    raw: str
    norm: str
    name_type: str  # "primary", "aka", "fka", "nka"
    sdn_type: str  # individual / entity / vessel / aircraft


@dataclass
class Entity:
    ent_num: int
    name: str
    sdn_type: str
    programs: list[str]
    countries: list[str] = field(default_factory=list)


@dataclass
class SanctionsList:
    entities: dict[int, Entity]
    names: list[NameRecord]
    version: dict


def _read_rows(path: Path) -> list[list[str]]:
    # OFAC CSVs are ASCII/Latin-1, have no header, and end with a DOS EOF (0x1A) byte.
    text = path.read_bytes().decode("latin-1").replace("\x1a", "")
    return [row for row in csv.reader(io.StringIO(text)) if row and row[0].strip()]


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_sdn(data_dir: str | Path) -> SanctionsList:
    data_dir = Path(data_dir)
    entities: dict[int, Entity] = {}
    names: list[NameRecord] = []
    for row in _read_rows(data_dir / "sdn.csv"):
        ent = int(row[0])
        sdn_type = SDN_TYPES.get(_clean(row[2]).lower(), "entity")
        programs = [p.strip() for p in _clean(row[3]).replace("] [", "];[").split(";") if p.strip()]
        entities[ent] = Entity(ent, row[1].strip(), sdn_type, programs)
        norm = normalise(row[1], individual=sdn_type == "individual")
        if norm:
            names.append(NameRecord(ent, row[1].strip(), norm, "primary", sdn_type))
    alt_path = data_dir / "alt.csv"
    if alt_path.exists():
        for row in _read_rows(alt_path):
            ent = int(row[0])
            if ent not in entities:
                continue
            e = entities[ent]
            norm = normalise(row[3], individual=e.sdn_type == "individual")
            if norm:
                names.append(NameRecord(ent, row[3].strip(), norm, _clean(row[2]).lower() or "aka", e.sdn_type))
    add_path = data_dir / "add.csv"
    if add_path.exists():
        for row in _read_rows(add_path):
            ent = int(row[0])
            country = _clean(row[4]) if len(row) > 4 else ""
            if ent in entities and country and country not in entities[ent].countries:
                entities[ent].countries.append(country)
    version = build_version(data_dir, len(entities), len(names))
    return SanctionsList(entities, names, version)


def build_version(data_dir: Path, n_entities: int, n_names: int) -> dict:
    hashes = {f: file_sha256(data_dir / f) for f in ("sdn.csv", "alt.csv", "add.csv") if (data_dir / f).exists()}
    combined = hashlib.sha256("".join(hashes[k] for k in sorted(hashes)).encode()).hexdigest()
    manifest_path = data_dir / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    sdn_meta = manifest.get("files", {}).get("sdn.csv", {})
    return {
        "list": "OFAC SDN (sdn.csv + alt.csv + add.csv)",
        "list_id": combined[:12],
        "file_sha256": hashes,
        "ofac_folder_date": sdn_meta.get("ofac_folder_date"),
        "downloaded_at_utc": manifest.get("downloaded_at_utc"),
        "entities": n_entities,
        "names": n_names,
    }
