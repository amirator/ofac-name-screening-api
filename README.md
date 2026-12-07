# OFAC Name-Screening API

**Author:** Amir Khan · **Type:** HTTP service + measured matcher, on public data · **Status:** complete public repository, CI passing; not deployed

A FastAPI service that screens a vendor or person name against the US Treasury OFAC Specially Designated Nationals (SDN) list and answers **clear**, **review** or **block**, with the matched SDN entry, the score and the rule that fired.

## Business question

A procurement team onboards a new vendor. Can a small service check the name against the SDN list fast enough to sit inside the onboarding form, still catch a sanctioned name that was mistyped, reordered or entered under an alias, and send only a handful of legitimate vendors to a person for review?

## Finding

On the held-out half of the list (thresholds were chosen on the other half):

- **Recall: 99.3%** of 36,040 damaged real SDN names were sent to review or block, with the correct SDN entry among the matches. Exact match on the normalised name, the baseline, caught 42.8%. Block alone caught 85.2%.
- **False-review rate: 0.86%** of 9,331 real non-sanctioned names (Fulton County vendors and members of Congress) went to review, and 0.03% were blocked. For the Fulton County vendor names alone the rates were 2.04% review and 0.06% block. Screening all 6,069 Fulton vendor names would send about 124 to review and 4 to block.
- **Speed:** with 4 users and 4 server workers on one 8-CPU cloud VM, single-name requests took p50 2 ms, p95 3 ms and p99 5 ms. The candidate index made the same decision as a brute-force scan on all 3,000 sampled queries and was about 71 times faster (p50 0.40 ms vs 28.5 ms per name, without HTTP).

## Recommendation

- Start with **review at a score of 83.5 or more** and **block at 91 or more**. Treat "block" as *hold and send to compliance*, not as automatic rejection: 0.03% of legitimate names still reach the block band, and a name alone cannot prove who someone is.
- Always load **alt.csv**. Without the aliases, recall on alias queries falls from 100.0% to 45.1%.
- Budget review time for about **2.11% of new vendors** if the vendor base looks like Fulton County's. In most of those reviews that I read, a generic company word ("Solutions", "Technologies", "Enterprises") sits next to a short first word that looks alike, as in "Court Solutions LLC" against "CLOUD SOLUTIONS LLC". Down-weighting such common words is the obvious next step. I have not built or measured it.
- A dropped word almost never reaches block (16.7%). That is intended: a partial name match should go to a person.

![Recall by damage type and the threshold trade-off](reports/figures/recall_and_tradeoff.png)

## Results (held-out test half)

SDN list: OFAC publication folder dated **2026-12-01**, downloaded **2026-12-07T05:02:43 UTC** (19,630 SDN entries, 39,888 primary names and aliases). List ID `3970500aa9b6`, from the SHA-256 hashes of the three files.

### Recall on scripted damage to real SDN names

| Damage applied to the real name | Queries | Exact-match baseline | Review or block (≥ 83.5) | Block (≥ 91) |
|---|---|---|---|---|
| One-letter typo (substitute, delete, insert or swap) | 8,594 | 9.4% | 98.5% | 92.3% |
| One distinctive word dropped (names with 3 or more) | 5,623 | 2.1% | 98.0% | 16.7% |
| Word order changed (surname first, legal form moved) | 8,684 | 15.6% | 100.0% | 100.0% |
| Accents added (the CSV is plain ASCII) | 8,785 | 100.0% | 100.0% | 100.0% |
| An alias from alt.csv typed instead of the primary name | 4,354 | 100.0% | 100.0% | 100.0% |
| **All** | **36,040** | **42.8%** | **99.3%** | **85.2%** |

A query counts as caught only if the source SDN entry itself scores above the threshold. A different entry crossing it does not count. The exact-match baseline is the order-sensitive normalised string. The accent and alias rows mostly test the normaliser and the alias table, so they are easy by construction.

### False alerts on real names that should not match

| Name set (test half) | Names | Review | Block | Review or block |
|---|---|---|---|---|
| Fulton County, GA vendor legal names | 3,085 | 2.04% | 0.06% | 2.11% |
| US Congress members, current and past | 6,246 | 0.27% | 0.02% | 0.29% |
| **All** | **9,331** | **0.86%** | **0.03%** | **0.89%** |

The exact-match baseline raised no alerts on these names, and it missed most damaged names. The 25 highest-scoring false alerts are in [`reports/top_false_alerts_test.csv`](reports/top_false_alerts_test.csv). The top three are "Andrew Johnson" (Congress) against the SDN individual written "ANDRE, Johnson", "Farratech, Inc." against "FARATECH", and "Group 9, LLC" against "LLC GROUP 99".

### Speed

| Measurement | p50 | p95 | p99 | Throughput |
|---|---|---|---|---|
| Matcher only, candidate index (one thread, 500 names) | 0.40 ms | – | 0.62 ms | – |
| Matcher only, brute force over all names (same 500) | 28.5 ms | – | 33.9 ms | – |
| `POST /screen`, light load (4 users, 4 workers, 45 s) | 2 ms | 3 ms | 5 ms | 725.3 req/s |
| `POST /screen/batch` of 50 names, light load | 29 ms | 34 ms | 51 ms | 78 req/s |
| `POST /screen`, saturation (32 users, 4 workers, 60 s) | 20 ms | 54 ms | 73 ms | 705.5 req/s |
| `POST /screen/batch` of 50 names, saturation | 210 ms | 360 ms | 440 ms | 78.6 req/s |

The load tests used Locust with no think time, 9 single requests to 1 batch request, and real test-half names. There were 0 failed requests under light load and 0 under saturation. Hardware: Intel(R) Xeon(R) Processor, 8 logical CPUs, 15.6 GB RAM, Python 3.13.5, on a shared cloud VM with other work running, with Locust on the same machine. Treat these as one machine's numbers, not a benchmark. Locust rounds percentiles to its histogram buckets. Full output: [`reports/loadtest_summary.json`](reports/loadtest_summary.json).

### What I tried and dropped

- **Phonetic rule (Metaphone keys, jellyfish).** I ran it as an ablation, with thresholds chosen again on the train half. The review threshold became 84, test recall 99.3% and false alerts 0.88%. It added almost nothing, and in an earlier run it produced odd matches such as "PARTY CITY" against "PROTEI ST LTD". It is off by default (`use_phonetic=False`).
- **A recall target for choosing the review threshold.** In an earlier run, "catch 95% of damaged train names" was easily met because the accent and alias queries are trivial. That pushed the threshold up to 90, which missed typos in short names. The review threshold now comes from an alert budget on legitimate names instead.

## What weakens these numbers

- **The damage is scripted.** Typos, dropped words and reorderings are generated edits of real SDN names, seeded and reproducible. They are not real-world misspellings, and real data entry errors may be harder.
- **The legitimate names are American.** Fulton County vendors and Congress members rarely look like the Arabic, Persian, Russian or Chinese names common on the SDN list. A vendor base from those regions will see a higher false-review rate than measured here.
- **The normaliser was tuned after looking at errors.** I revised it three times (legal-form typos, transliterated Russian legal forms, legal forms in the word-order damage) after reading missed examples, and some came from the test half. The thresholds were chosen only on the train half, and a test checks that. The matching rules themselves were not tuned blind.
- **Names only.** No date of birth, country, ID numbers or addresses go into the score. Real screening uses them to close most of these reviews.
- **The non-sanctioned names are assumed non-sanctioned.** None of the top false alerts that I inspected was the SDN person or company itself, but I did not check every name.

## How it works

1. **Load** sdn.csv, alt.csv (aliases) and add.csv (address countries) into one table of names grouped by SDN entry number. OFAC writes individuals as "SURNAME, Given names", so those are reordered.
2. **Normalise.** Transliterate to ASCII (Unidecode), fold case and punctuation, and fix one-letter typos in long legal-form words. Then remove legal forms in English and transliterated Russian (LLC, Ltd, JSC, GmbH, SA, "Limited Liability Company", "Obshchestvo s Ogranichennoy Otvetstvennostyu"...) and "the".
3. **Find candidates.** The name's character trigrams are TF-IDF weighted and compared with every list name in one sparse matrix product (SciPy), and only the top 64 names are scored. Exact keys are looked up in a dictionary, so exact matches never depend on the shortlist.
4. **Score** with RapidFuzz. The highest of these wins:
   - `exact`: the same words in any order scores 100.
   - `token_sort`: the RapidFuzz similarity of the sorted words.
   - `token_subset`: one name's words contained in the other's, scoring at most 90. It applies only when both names have 2 or more words and the shorter covers at least 60% of the longer, so a dropped or added middle name goes to review, not block.
   - Names of 4 characters or fewer (acronyms such as "PKK") must match exactly.
5. **Decide.** Clear below 83.5, review from 83.5, block from 91. Review is the lowest threshold that kept train false alerts within the 1% alert budget. Block is the lowest threshold at or above that with at most 0.1% of train legitimate names blocked. A name with no letters or digits left after normalisation returns **review** (rule `unscreenable`), never clear.
6. **Split.** SDN entries are split into halves by a hash of the entry number, so every alias of an entry is on the same side. Legitimate names are split by a hash of the normalised name. Tests check both.

### The service

| Route | What it does |
|---|---|
| `POST /screen` | One name. Returns the decision, score, rule, normalised name, matches (SDN entry, matched alias, programs, address countries), list version and thresholds |
| `POST /screen/batch` | Up to 1,000 names in one request, screened against one list snapshot, with decision counts |
| `GET /list-version` | List ID, SHA-256 of each file, OFAC folder date, download time, entry and name counts, thresholds in force |
| `GET /health` | Liveness and the loaded list ID (no key needed) |
| `POST /admin/reload` | Re-reads the list files from the configured folder and swaps them in. Needs an admin key |

- **Auth:** `X-API-Key` header, compared in constant time. The service will not start without keys.
- **Limits:** names of 1–300 characters, at most 1,000 batch items and 1 MB bodies, enforced with or without a Content-Length header.
- **Errors:** always `{"error": {"code", "message"}}`, with 400, 401, 413, 422 or 503.
- **Safe reload:** a request reads one immutable snapshot (matcher, list version and thresholds) at its start. A reload builds the new snapshot fully, then swaps a single reference. In-flight requests finish on the old list.
- **Audit log:** one JSON line per decision in `logs/audit.jsonl`, written by a background queue listener. Each line holds the UTC time, request ID, batch item ID, a hash of the API key (never the key), the name as entered and normalised, the type filter, decision, score, rule, top SDN entry, list ID, thresholds and latency.

```bash
make serve                       # SCREEN_API_KEYS=dev-local-key, http://127.0.0.1:8000/docs
curl -s -X POST localhost:8000/screen -H 'X-API-Key: dev-local-key' \
  -H 'Content-Type: application/json' -d '{"name": "Banco Nacionl de Cuba"}'
```

![Swagger UI: POST /screen with a misspelt SDN name](docs/screenshots/docs_screen_try.png)

More screenshots: [`docs/screenshots/docs_overview.png`](docs/screenshots/docs_overview.png). Both were taken of the running service with Playwright and headless Chrome.

## Tests

`make test` runs:

- endpoint tests for every route and error path (FastAPI TestClient);
- Schemathesis property-based tests generated from the OpenAPI schema;
- a reload-under-traffic test: 4 threads screen while the list is swapped 6 times between two real OFAC excerpts, and every answer must match exactly one list version;
- normaliser and matcher unit tests, including index against brute force;
- leakage checks: one side per SDN entry, thresholds that do not move when every test row is changed, and headline numbers recomputed from the saved rows;
- a README drift test: every number above is rendered from `reports/*.json` by `make readme`.

Schemathesis found four real problems during the build, and all are fixed:

- Malformed JSON returned an undocumented 400 in a different error format.
- 405 replies dropped the `Allow` header.
- A schema-valid name such as `":"` was rejected with 422. Such names now return review/unscreenable instead.
- `"max_matches": true` was accepted as 1 because of Pydantic's lax coercion. Booleans and strings are now rejected, while 1.0 is still accepted, as JSON Schema allows.

## Run it

```bash
make setup        # .venv with pinned requirements-dev.txt
make all          # evaluate -> figures -> test fixtures -> README -> tests (or ./run.sh without make)
make loadtest     # two Locust profiles; numbers depend on the machine
make screenshots  # needs Chrome or Chromium
make data         # re-download OFAC + name sets; the numbers will change with the list
```

CI (`.github/workflows/ci.yml`) runs the tests on Ubuntu and Windows with Python 3.12 and 3.13, and has a job that builds and smoke-tests the Docker image. CI has run on GitHub Actions: the first run failed (an invalid Docker container name in the workflow, and a double `AuditLog.close()` that Python 3.12's `QueueListener.stop()` rejects), both were fixed, and [run 47757942801](https://github.com/amirator/ofac-name-screening-api/actions/runs/47757942801) passed all five jobs (46 tests on Ubuntu and Windows with Python 3.12 and 3.13, and the Docker smoke test).

## Docker

```bash
docker build -t ofac-screening .
docker run -p 8000:8000 -e SCREEN_API_KEYS=change-me ofac-screening
```

**Status:** Built and smoke-tested in CI, not on the development machine: Docker is not installed on the machine this was built on, so the Dockerfile's steps were first replayed in a clean virtual environment (only requirements-service.txt, the same /app file layout, environment variables and uvicorn command), and that copy answered /health and screened a name. The CI docker job then built the image on a GitHub-hosted runner, started it, got /health and a block decision for a sanctioned name (GitHub Actions run 47757942801, passed). The image is not published to a registry and the service is not deployed. Details: [`reports/docker_check.json`](reports/docker_check.json).

**Deploying (not done).** The image is self-contained (list snapshot and thresholds inside, configuration by environment variables). It could run on any container host with a free tier, such as Google Cloud Run, Fly.io or Render: push the image, set `SCREEN_API_KEYS` and `SCREEN_ADMIN_KEYS` as secrets, and point the health check at `/health`. A daily list refresh would run `scripts/download_data.py` into the data folder, then call `POST /admin/reload`. Nothing here has been deployed.

## Data and licences

| Data | Source | Licence |
|---|---|---|
| SDN list: sdn.csv, alt.csv, add.csv | US Treasury OFAC, https://www.treasury.gov/ofac/downloads/sdn.csv (redirects to the Sanctions List Service); folder 2026-12-01, downloaded 2026-12-07T05:02:43 UTC | US government publication |
| Vendor legal names | Fulton County, GA open data, vendor payments, https://data.fultoncountyga.gov/resource/mxhc-krcg.json | CC BY 4.0 |
| Congress member names | https://github.com/unitedstates/congress-legislators | CC0 1.0 |

`data/raw/MANIFEST.json` records every URL, final redirect path, size and SHA-256. The code is MIT licensed (see `LICENSE`).

## What this project does not claim

- It does not provide legal sanctions compliance, and it covers no list other than OFAC SDN (not the Consolidated list, EU, UK or UN lists).
- A "clear" does not mean a person or company is not sanctioned.
- The damaged names are scripted edits of real names, not real-world misspellings.
- The latency figures come from one shared machine, not a production benchmark.
- It has not been deployed. The Docker image was built and smoke-tested only inside the CI job on a GitHub-hosted runner; it was never built on the machine this was developed on, and it is not published to any registry.

## Layout

```
src/screening/   normalise.py · lists.py · matcher.py · decision.py · service.py · api.py · audit.py · config.py
                 perturb.py · evaluate.py · figures.py · readme.py
scripts/         download_data.py · make_fixtures.py · run_loadtest.py · docker_check.py · screenshots.py
loadtest/        locustfile.py
tests/           API, contract (Schemathesis), reload, matcher, normaliser, evaluation integrity, README drift
reports/         metrics.json · thresholds.json · threshold_sweep.csv · *_scored.csv.gz · loadtest_summary.json · figures/
data/raw/        the OFAC and name-set snapshot used for every number above; data/fixtures/ = small real excerpts for tests
```
