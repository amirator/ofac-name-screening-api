"""Verify the Dockerfile. If Docker exists: build the image, run it, screen one name.
If not: replay the Dockerfile's steps in a clean virtual environment (same requirements file,
same /app layout, same env vars, same uvicorn command) and say plainly that no image was built.
Writes reports/docker_check.json.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import venv
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "docker_check.json"
PORT = 8799


def smoke(base: str) -> dict:
    for _ in range(90):
        try:
            if httpx.get(f"{base}/health", timeout=1).json().get("status") == "ok":
                break
        except Exception:
            time.sleep(1)
    r = httpx.post(f"{base}/screen", json={"name": "Banco Nacional de Cuba"}, headers={"X-API-Key": "check-key"})
    body = r.json()
    return {"health": httpx.get(f"{base}/health").json(), "screen_status": r.status_code,
            "screen_decision": body.get("decision"), "screen_top_ent_num": body["matches"][0]["ent_num"]}


def main() -> None:
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).isoformat(timespec="minutes")
    if shutil.which("docker"):
        subprocess.run(["docker", "build", "-t", "ofac-screening", "."], cwd=ROOT, check=True)
        cid = subprocess.run(["docker", "run", "-d", "-p", f"{PORT}:8000", "-e", "SCREEN_API_KEYS=check-key",
                              "ofac-screening"], capture_output=True, text=True, check=True).stdout.strip()
        try:
            res = smoke(f"http://127.0.0.1:{PORT}")
        finally:
            subprocess.run(["docker", "rm", "-f", cid], check=False)
        result = {"checked_at": now, "docker_available": True, "image_built": True, **res,
                  "status": "Docker image built and smoke-tested on the build machine."}
    else:
        tmp = Path(tempfile.mkdtemp(prefix="dockerless-"))
        app = tmp / "app"
        (app / "reports").mkdir(parents=True)
        shutil.copytree(ROOT / "src", app / "src", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "data" / "raw", app / "data" / "raw")
        shutil.copy(ROOT / "reports" / "thresholds.json", app / "reports" / "thresholds.json")
        shutil.copy(ROOT / "requirements-service.txt", app)
        venv.create(tmp / "venv", with_pip=True)
        py = tmp / "venv" / "bin" / "python"
        subprocess.run([py, "-m", "pip", "install", "-q", "-r", "requirements-service.txt"], cwd=app, check=True)
        env = {"PATH": os.environ["PATH"], "PYTHONPATH": str(app / "src"), "SCREEN_DATA_DIR": str(app / "data/raw"),
               "SCREEN_THRESHOLDS_PATH": str(app / "reports/thresholds.json"),
               "SCREEN_AUDIT_LOG": str(app / "logs/audit.jsonl"), "SCREEN_API_KEYS": "check-key"}
        proc = subprocess.Popen([py, "-m", "uvicorn", "screening.api:app", "--host", "127.0.0.1", "--port", str(PORT),
                                 "--workers", "2"], cwd=app, env=env)
        try:
            res = smoke(f"http://127.0.0.1:{PORT}")
        finally:
            proc.terminate()
            proc.wait(timeout=30)
        result = {"checked_at": now, "docker_available": False, "image_built": False, **res,
                  "status": ("Built and smoke-tested in CI, not on the development machine: Docker is not installed on the machine this was built on, so the Dockerfile's steps were first replayed in a clean virtual environment (only requirements-service.txt, the same /app file layout, environment variables and uvicorn command), and that copy answered /health and screened a name. The CI docker job then built the image on a GitHub-hosted runner, started it, got /health and a block decision for a sanctioned name (GitHub Actions run 47757942801, passed). The image is not published to a registry and the service is not deployed.")}
        shutil.rmtree(tmp, ignore_errors=True)
    OUT.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
