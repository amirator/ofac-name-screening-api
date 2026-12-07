"""Structured audit log: one JSON line per screening decision, written off the request thread."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import logging.handlers
import queue
from pathlib import Path


class AuditLog:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._q: queue.Queue = queue.Queue(-1)
        self._logger = logging.getLogger(f"screening.audit.{id(self)}")
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False
        self._logger.addHandler(logging.handlers.QueueHandler(self._q))
        fh = logging.FileHandler(path, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(message)s"))
        self._listener = logging.handlers.QueueListener(self._q, fh)
        self._listener.start()
        self._closed = False

    def write(self, record: dict) -> None:
        record = {"ts_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds"), **record}
        self._logger.info(json.dumps(record, ensure_ascii=False, separators=(",", ":")))

    def close(self) -> None:
        """Flush and stop the writer. Safe to call twice: QueueListener.stop() raises on Python 3.12 if repeated."""
        if self._closed:
            return
        self._closed = True
        self._listener.stop()
        for h in self._listener.handlers:
            h.close()


def key_id(api_key: str) -> str:
    """Never log the key itself; log a short hash that identifies which key was used."""
    return hashlib.sha256(api_key.encode()).hexdigest()[:10]
