PY ?= .venv/bin/python
export PYTHONPATH := src
KEY ?= dev-local-key

.PHONY: setup data fixtures evaluate figures readme loadtest test serve all screenshots
all: evaluate figures fixtures readme test   ## measure, chart, regenerate README, run tests

setup:                 ## virtual environment with pinned packages
	python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt

data:                  ## re-download OFAC SDN + negative name sets (changes the numbers!)
	$(PY) scripts/download_data.py

evaluate:              ## recall / false alerts / thresholds / index vs brute force -> reports/
	$(PY) -m screening.evaluate

figures:
	$(PY) -m screening.figures

fixtures:              ## small real OFAC excerpts used by the tests
	$(PY) scripts/make_fixtures.py

readme:                ## README.md is rendered from docs/README.template.md + reports/*.json
	$(PY) -m screening.readme

loadtest:              ## two Locust profiles against 4 uvicorn workers
	$(PY) scripts/run_loadtest.py --users 4 --seconds 45 --label light
	$(PY) scripts/run_loadtest.py --users 32 --seconds 60 --label saturation

screenshots:           ## Swagger UI screenshots with Playwright + Chrome
	$(PY) scripts/screenshots.py

test:
	$(PY) -m pytest -q

serve:
	SCREEN_API_KEYS=$(KEY) SCREEN_ADMIN_KEYS=$(KEY)-admin $(PY) -m uvicorn screening.api:app --port 8000
