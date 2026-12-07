"""Service settings, read from environment variables with the SCREEN_ prefix."""
from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SCREEN_")

    data_dir: Path = ROOT / "data" / "raw"
    thresholds_path: Path = ROOT / "reports" / "thresholds.json"
    audit_log: Path = ROOT / "logs" / "audit.jsonl"
    # Comma-separated. Clients send one in the X-API-Key header.
    api_keys: str = ""
    # Comma-separated. Only these keys may call POST /admin/reload.
    admin_keys: str = ""
    max_batch: int = 1000
    max_body_bytes: int = 1_000_000
    max_name_chars: int = 300
    top_k: int = 64

    def key_set(self, admin: bool = False) -> set[str]:
        raw = self.admin_keys if admin else self.api_keys
        return {k.strip() for k in raw.split(",") if k.strip()}
