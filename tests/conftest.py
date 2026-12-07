import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from screening.api import create_app  # noqa: E402
from screening.config import Settings  # noqa: E402

FIX = ROOT / "data" / "fixtures"
KEY, ADMIN = "test-key", "test-admin-key"
H = {"X-API-Key": KEY}


@pytest.fixture()
def data_dir(tmp_path: Path) -> Path:
    d = tmp_path / "list"
    shutil.copytree(FIX / "sdn_a", d)
    return d


@pytest.fixture()
def settings(data_dir: Path, tmp_path: Path) -> Settings:
    return Settings(data_dir=data_dir, thresholds_path=FIX / "thresholds.json", audit_log=tmp_path / "audit.jsonl",
                    api_keys=KEY, admin_keys=ADMIN)


@pytest.fixture()
def client(settings: Settings):
    with TestClient(create_app(settings)) as c:
        yield c
