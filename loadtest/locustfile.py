"""Locust load test. Names come from reports/loadtest_names.txt (real test-half queries:
damaged SDN names and Fulton/Congress names), so the mix of clear/review/block is realistic."""
import os
import random
from pathlib import Path

from locust import HttpUser, between, task

NAMES = Path(__file__).resolve().parents[1].joinpath("reports", "loadtest_names.txt").read_text().splitlines()
KEY = os.environ.get("SCREEN_API_KEY", "dev-local-key")


class Screener(HttpUser):
    wait_time = between(0, 0)

    @task(9)
    def screen(self):
        self.client.post("/screen", json={"name": random.choice(NAMES)}, headers={"X-API-Key": KEY}, name="/screen")

    @task(1)
    def batch(self):
        items = [{"id": str(i), "name": n} for i, n in enumerate(random.sample(NAMES, 50))]
        self.client.post("/screen/batch", json={"items": items}, headers={"X-API-Key": KEY}, name="/screen/batch (50)")
