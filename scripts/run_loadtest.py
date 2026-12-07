"""Start the API with uvicorn workers, run Locust headless, and write reports/loadtest_summary.json.

Usage: python scripts/run_loadtest.py [--workers 4] [--users 32] [--seconds 60] [--label saturation]
  make loadtest runs two profiles: "light" (4 users) and "saturation" (32 users), no think time.
The numbers depend on the machine; the summary records CPU model, cores, RAM and settings.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
PORT = 8765
KEY = "loadtest-key"


def hardware() -> dict:
    model = ""
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                model = line.split(":", 1)[1].strip()
                break
        mem_kb = int(next(x for x in Path("/proc/meminfo").read_text().splitlines() if x.startswith("MemTotal")).split()[1])
    except Exception:  # non-Linux
        mem_kb = 0
    return {"cpu_model": model or platform.processor(), "logical_cpus": os.cpu_count(),
            "ram_gb": round(mem_kb / 1024 / 1024, 1), "os": platform.platform(), "python": platform.python_version(),
            "note": "Shared cloud VM; other processes were running. Server and Locust ran on the same machine."}


def names_file() -> None:
    pos = pd.read_csv(REPORTS / "positives_scored.csv.gz")
    neg = pd.read_csv(REPORTS / "negatives_scored.csv.gz")
    pos = pos[pos.split == "test"].sample(2000, random_state=1)["query"]
    neg = neg[neg.split == "test"].sample(2000, random_state=1)["query"]
    (REPORTS / "loadtest_names.txt").write_text("\n".join(pd.concat([pos, neg]).astype(str)) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--users", type=int, default=32)
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--label", default="saturation")
    a = ap.parse_args()
    names_file()
    env = {**os.environ, "SCREEN_API_KEYS": KEY, "SCREEN_AUDIT_LOG": str(ROOT / "logs" / "loadtest_audit.jsonl"),
           "PYTHONPATH": str(ROOT / "src")}
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "screening.api:app", "--port", str(PORT),
                               "--workers", str(a.workers), "--log-level", "warning"], env=env, cwd=ROOT)
    try:
        for _ in range(120):
            try:
                if httpx.get(f"http://127.0.0.1:{PORT}/health", timeout=1).json()["status"] == "ok":
                    break
            except Exception:
                pass
            time.sleep(0.5)
        time.sleep(3)  # let every worker finish loading the list
        out = REPORTS / "loadtest" / f"locust_{a.label}"
        out.parent.mkdir(exist_ok=True)
        subprocess.run([sys.executable, "-m", "locust", "-f", str(ROOT / "loadtest" / "locustfile.py"), "--headless",
                        "-u", str(a.users), "-r", str(a.users), "-t", f"{a.seconds}s", "--host",
                        f"http://127.0.0.1:{PORT}", "--csv", str(out), "--only-summary", "--processes", "2"],
                       env={**env, "SCREEN_API_KEY": KEY}, check=True, cwd=ROOT)
    finally:
        server.terminate()
        server.wait(timeout=30)
    rows = list(csv.DictReader(open(f"{out}_stats.csv")))
    stats = {}
    for r in rows:
        stats[r["Name"]] = {"requests": int(r["Request Count"]), "failures": int(r["Failure Count"]),
                            "rps": round(float(r["Requests/s"]), 1), "p50_ms": float(r["50%"]),
                            "p95_ms": float(r["95%"]), "p99_ms": float(r["99%"]), "max_ms": float(r["Max Response Time"])}
    summary = {"label": a.label, "settings": {"uvicorn_workers": a.workers, "locust_users": a.users, "seconds": a.seconds,
                            "locust_processes": 2, "task_mix": "9 single /screen : 1 batch of 50"},
               "hardware": hardware(), "results": stats,
               "note": "Locust reports percentiles rounded to its histogram buckets."}
    path = REPORTS / "loadtest_summary.json"
    allp = json.loads(path.read_text()) if path.exists() else {}
    allp[a.label] = summary
    path.write_text(json.dumps(allp, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
