"""Property-based contract tests generated from the OpenAPI schema (Schemathesis)."""
import schemathesis
from hypothesis import HealthCheck, settings as hsettings

from conftest import FIX, KEY

from screening.api import create_app
from screening.config import Settings

import tempfile
from pathlib import Path

_app = create_app(Settings(data_dir=FIX / "sdn_a", thresholds_path=FIX / "thresholds.json",
                           audit_log=Path(tempfile.mkdtemp()) / "audit.jsonl", api_keys=KEY, admin_keys="adm"))
schema = schemathesis.openapi.from_asgi("/openapi.json", _app)


@schema.include(path_regex="^/(screen|screen/batch|list-version|health)$").parametrize()
@hsettings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))
def test_api_contract(case):
    case.call_and_validate(headers={"X-API-Key": KEY})
