# OFAC Name-Screening API

**Author:** Amir Khan · **Type:** HTTP service + measured matcher, on public data · **Status:** complete public repository, CI passing; not deployed

A FastAPI service that screens a vendor or person name against the US Treasury OFAC Specially Designated Nationals (SDN) list and answers **clear**, **review** or **block**, with the matched SDN entry, the score and the rule that fired.

## Business question

A procurement team onboards a new vendor. Can a small service check the name against the SDN list fast enough to sit inside the onboarding form, still catch a sanctioned name that was mistyped, reordered or entered under an alias, and send only a handful of legitimate vendors to a person for review?

## Finding

On the held-out half of the list (thresholds were chosen on the other half):

- **Recall: $recall_rb** of $n_pos damaged real SDN names were sent to review or block, with the correct SDN entry among the matches. Exact match on the normalised name, the baseline, caught $recall_exact. Block alone caught $recall_b.
- **False-review rate: $fr_all** of $n_neg real non-sanctioned names (Fulton County vendors and members of Congress) went to review, and $fb_all were blocked. For the Fulton County vendor names alone the rates were $fr_fulton review and $fb_fulton block. Screening all $fulton_total Fulton vendor names would send about $fulton_reviews to review and $fulton_blocks to block.
- **Speed:** with 4 users and 4 server workers on one 8-CPU cloud VM, single-name requests took p50 $light_single_p50 ms, p95 $light_single_p95 ms and p99 $light_single_p99 ms. The candidate index made the same decision as a brute-force scan on all $ivb_n sampled queries and was about $speedup times faster (p50 $idx_p50 ms vs $bf_p50 ms per name, without HTTP).

## Recommendation

- Start with **review at a score of $review or more** and **block at $block or more**. Treat "block" as *hold and send to compliance*, not as automatic rejection: $fb_all of legitimate names still reach the block band, and a name alone cannot prove who someone is.
- Always load **alt.csv**. Without the aliases, recall on alias queries falls from $alias_full to $alias_primary.
- Budget review time for about **$fa_fulton of new vendors** if the vendor base looks like Fulton County's. In most of those reviews that I read, a generic company word ("Solutions", "Technologies", "Enterprises") sits next to a short first word that looks alike, as in "Court Solutions LLC" against "CLOUD SOLUTIONS LLC". Down-weighting such common words is the obvious next step. I have not built or measured it.
- A dropped word almost never reaches block ($drop_token_b). That is intended: a partial name match should go to a person.

![Recall by damage type and the threshold trade-off](reports/figures/recall_and_tradeoff.png)

## Results (held-out test half)

SDN list: OFAC publication folder dated **$folder_date**, downloaded **$downloaded_utc** ($entities SDN entries, $names primary names and aliases). List ID `$list_id`, from the SHA-256 hashes of the three files.

### Recall on scripted damage to real SDN names

| Damage applied to the real name | Queries | Exact-match baseline | Review or block (≥ $review) | Block (≥ $block) |
|---|---|---|---|---|
| One-letter typo (substitute, delete, insert or swap) | $typo_n | $typo_ex | $typo_rb | $typo_b |
| One distinctive word dropped (names with 3 or more) | $drop_token_n | $drop_token_ex | $drop_token_rb | $drop_token_b |
| Word order changed (surname first, legal form moved) | $word_order_n | $word_order_ex | $word_order_rb | $word_order_b |
| Accents added (the CSV is plain ASCII) | $diacritic_n | $diacritic_ex | $diacritic_rb | $diacritic_b |
| An alias from alt.csv typed instead of the primary name | $alias_n | $alias_ex | $alias_rb | $alias_b |
| **All** | **$n_pos** | **$recall_exact** | **$recall_rb** | **$recall_b** |

A query counts as caught only if the source SDN entry itself scores above the threshold. A different entry crossing it does not count. The exact-match baseline is the order-sensitive normalised string. The accent and alias rows mostly test the normaliser and the alias table, so they are easy by construction.

### False alerts on real names that should not match

| Name set (test half) | Names | Review | Block | Review or block |
|---|---|---|---|---|
| Fulton County, GA vendor legal names | $n_fulton | $fr_fulton | $fb_fulton | $fa_fulton |
| US Congress members, current and past | $n_congress | $fr_congress | $fb_congress | $fa_congress |
| **All** | **$n_neg** | **$fr_all** | **$fb_all** | **$fa_all** |

The exact-match baseline raised no alerts on these names, and it missed most damaged names. The 25 highest-scoring false alerts are in [`reports/top_false_alerts_test.csv`](reports/top_false_alerts_test.csv). The top three are "Andrew Johnson" (Congress) against the SDN individual written "ANDRE, Johnson", "Farratech, Inc." against "FARATECH", and "Group 9, LLC" against "LLC GROUP 99".

### Speed

| Measurement | p50 | p95 | p99 | Throughput |
|---|---|---|---|---|
| Matcher only, candidate index (one thread, 500 names) | $idx_p50 ms | – | $idx_p99 ms | – |
| Matcher only, brute force over all names (same 500) | $bf_p50 ms | – | $bf_p99 ms | – |
| `POST /screen`, light load ($light_users users, $light_workers workers, $light_secs s) | $light_single_p50 ms | $light_single_p95 ms | $light_single_p99 ms | $light_single_rps req/s |
| `POST /screen/batch` of 50 names, light load | $light_batch_p50 ms | $light_batch_p95 ms | $light_batch_p99 ms | $light_batch_rps req/s |
| `POST /screen`, saturation ($saturation_users users, $saturation_workers workers, $saturation_secs s) | $saturation_single_p50 ms | $saturation_single_p95 ms | $saturation_single_p99 ms | $saturation_single_rps req/s |
| `POST /screen/batch` of 50 names, saturation | $saturation_batch_p50 ms | $saturation_batch_p95 ms | $saturation_batch_p99 ms | $saturation_batch_rps req/s |

The load tests used Locust with no think time, 9 single requests to 1 batch request, and real test-half names. There were $light_single_fail failed requests under light load and $saturation_single_fail under saturation. Hardware: $hw, on a shared cloud VM with other work running, with Locust on the same machine. Treat these as one machine's numbers, not a benchmark. Locust rounds percentiles to its histogram buckets. Full output: [`reports/loadtest_summary.json`](reports/loadtest_summary.json).

### What I tried and dropped

- **Phonetic rule (Metaphone keys, jellyfish).** I ran it as an ablation, with thresholds chosen again on the train half. The review threshold became $ab_review, test recall $ab_recall and false alerts $ab_fa. It added almost nothing, and in an earlier run it produced odd matches such as "PARTY CITY" against "PROTEI ST LTD". It is off by default (`use_phonetic=False`).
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
5. **Decide.** Clear below $review, review from $review, block from $block. Review is the lowest threshold that kept train false alerts within the $alert_budget alert budget. Block is the lowest threshold at or above that with at most $max_false_block of train legitimate names blocked. A name with no letters or digits left after normalisation returns **review** (rule `unscreenable`), never clear.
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

**Status:** $docker_status Details: [`reports/docker_check.json`](reports/docker_check.json).

**Deploying (not done).** The image is self-contained (list snapshot and thresholds inside, configuration by environment variables). It could run on any container host with a free tier, such as Google Cloud Run, Fly.io or Render: push the image, set `SCREEN_API_KEYS` and `SCREEN_ADMIN_KEYS` as secrets, and point the health check at `/health`. A daily list refresh would run `scripts/download_data.py` into the data folder, then call `POST /admin/reload`. Nothing here has been deployed.

## Data and licences

| Data | Source | Licence |
|---|---|---|
| SDN list: sdn.csv, alt.csv, add.csv | US Treasury OFAC, https://www.treasury.gov/ofac/downloads/sdn.csv (redirects to the Sanctions List Service); folder $folder_date, downloaded $downloaded_utc | US government publication |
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
