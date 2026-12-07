"""The screening service core, independent of HTTP: a list snapshot that is swapped atomically."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .decision import Thresholds, load_thresholds
from .lists import load_sdn
from .matcher import Matcher
from .normalise import normalise


@dataclass(frozen=True)
class Snapshot:
    """Everything one request needs. Requests read `state.snapshot` once, so a reload that
    happens mid-request can never mix two list versions in one answer."""
    matcher: Matcher
    thresholds: Thresholds
    loaded_at_utc: str
    load_seconds: float

    @property
    def list_id(self) -> str:
        return self.matcher.version["list_id"]


def build_snapshot(data_dir: Path, thresholds_path: Path | None, top_k: int = 64) -> Snapshot:
    import datetime as dt

    t0 = time.perf_counter()
    m = Matcher(load_sdn(data_dir), top_k=top_k)
    th = load_thresholds(thresholds_path)
    return Snapshot(m, th, dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                    round(time.perf_counter() - t0, 3))


class ListState:
    def __init__(self) -> None:
        self.snapshot: Snapshot | None = None
        self._reload_lock = threading.Lock()

    def load(self, data_dir: Path, thresholds_path: Path | None, top_k: int = 64) -> Snapshot:
        with self._reload_lock:  # one reload at a time; readers never wait
            snap = build_snapshot(data_dir, thresholds_path, top_k)
            self.snapshot = snap  # single reference assignment = atomic swap
            return snap


SDN_TYPES = ("individual", "entity", "vessel", "aircraft")


def screen_one(snap: Snapshot, name: str, sdn_type: str = "any", max_matches: int = 5) -> dict:
    m = snap.matcher
    norm = normalise(name)
    if not norm:  # fail safe: a name we cannot read goes to a person, never to "clear"
        return {"decision": "review", "score": 0.0, "rule": "unscreenable", "normalised": "", "matches": []}
    hits = m.best_by_entity(norm, limit=50 if sdn_type != "any" else max_matches)
    matches = []
    for h in hits:
        rec = m.names[h["row"]]
        if sdn_type != "any" and rec.sdn_type != sdn_type:
            continue
        ent = m.list.entities[rec.ent_num]
        matches.append({
            "ent_num": rec.ent_num,
            "sdn_name": ent.name,
            "matched_name": rec.raw,
            "name_type": rec.name_type,
            "sdn_type": rec.sdn_type,
            "programs": ent.programs,
            "address_countries": ent.countries,
            "score": h["score"],
            "rule": h["rule"],
        })
        if len(matches) >= max_matches:
            break
    top = matches[0] if matches else None
    score = top["score"] if top else 0.0
    return {
        "decision": snap.thresholds.decide(score),
        "score": score,
        "rule": top["rule"] if top else "none",
        "normalised": norm,
        "matches": matches,
    }
