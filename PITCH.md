# OFAC Name-Screening API: pitch

**One line:** A tested FastAPI service that screens vendor names against the US Treasury OFAC SDN list. On held-out data it sent 99.3% of damaged real SDN names to review or block and flagged 0.89% of real non-sanctioned names, with p95 latency of 3 ms under light load (4 concurrent users) on one shared machine.

## CV bullets (independent portfolio project, github.com/amirator, published)

- Built a FastAPI sanctions name-screening service on the OFAC SDN list (19,630 entries, 39,888 names) with screen, batch, list-version and hot-reload endpoints, API-key auth, a per-decision JSON audit log, and pytest plus Schemathesis contract tests; Schemathesis found and I fixed four contract bugs.
- Measured the matcher on held-out data. 99.3% of 36,040 scripted typo, word-order, dropped-word, diacritic and alias variants of real SDN names went to review or block, against 42.8% for exact matching. 0.89% of 9,331 real Fulton County vendor and US Congress names were flagged, with thresholds chosen on the other half. The candidate index was about 71 times faster than a brute-force scan and gave identical decisions on 3,000 sampled names.

(Numbers from `reports/metrics.json` and `reports/loadtest_summary.json`, run 7 Dec 2026 on the OFAC list folder dated 2026-12-01.)

## Skills demonstrated

| Skill | Evidence | Honesty label |
|---|---|---|
| Python API development (FastAPI, Pydantic) | `src/screening/api.py`, 5 routes, typed models, error contract | built and tested locally |
| API testing (pytest TestClient, Schemathesis property-based) | `tests/` | passing locally and in CI (GitHub Actions run 47757942801: Ubuntu and Windows, Python 3.12 and 3.13) |
| Concurrency-safe hot reload | `service.py` snapshot swap, `tests/test_reload.py` | tested with threads |
| Fuzzy matching and normalisation (RapidFuzz, Unidecode, SciPy sparse index) | `normalise.py`, `matcher.py` | measured on real names |
| Evaluation design (entity-level split, threshold selection on train, ablation) | `evaluate.py`, `tests/test_evaluation_integrity.py` | scripted damage, not real misspellings |
| Load testing (Locust) | `reports/loadtest_summary.json` | one shared cloud VM, load generator on the same machine |
| Docker | `Dockerfile`, CI docker job | image built and smoke-tested only in the CI job on a GitHub runner (passed); never built on the development machine, not published to a registry |
| Cloud deployment | README "Deploying" section | **not deployed** |
| CI (GitHub Actions) | `.github/workflows/ci.yml` | ran on GitHub Actions: first run failed (Docker container name; Python 3.12 double `AuditLog.close()`), fixed, run 47757942801 passed all 5 jobs |
| Sanctions compliance | – | **not claimed**: OFAC SDN only, names only, not legal compliance |
