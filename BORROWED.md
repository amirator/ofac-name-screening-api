# What I borrowed, and from where

I studied these repositories on 7 Dec 2026 (star counts from the GitHub API that day). No code was copied. The ideas below were re-implemented in Python for this project.

| Repository | Stars | Licence | What I took |
|---|---|---|---|
| [moov-io/watchman](https://github.com/moov-io/watchman) | 528 | Apache-2.0 | Its name-preparation pipeline (`internal/prepare`) runs in stages: reorder OFAC individual names written "SURNAME, Given" (`pipeline_reorder.go`), canonicalise English legal forms ("limited liability company" → "llc", `pipeline_legal_forms.go`), and strip company suffixes (`pipeline_company_name_cleanup.go`). My `normalise.py` keeps that order and extends it with transliterated Russian legal forms and one-edit typo repair. From its README I took the idea that the match cutoff is a policy choice to document, not a constant ("`minMatch` is policy"), and that list download locations are operator configuration, not API input. That is why `/admin/reload` takes no path. |
| [opensanctions/yente](https://github.com/opensanctions/yente) | 192 | MIT | A screening API in typed, async-capable FastAPI. Its matching docs say a hit is not cause for alarm and should feed a human review process, with thresholds tuned to the use case. That shaped the three-way clear/review/block design and the "block = hold for compliance" recommendation. Like yente's `/match` endpoint, which takes several queries in one request, `/screen/batch` returns one result per client reference. |
| [opensanctions/nomenklatura](https://github.com/opensanctions/nomenklatura) | 275 | MIT | Its design notes describe building an inverted blocking index first and then comparing only the candidates. That is my trigram TF-IDF candidate index, measured against a brute-force scan. |
| [zhanymkanov/fastapi-best-practices](https://github.com/zhanymkanov/fastapi-best-practices) | 18,380 | none stated | It splits settings with pydantic `BaseSettings` (`config.py`, `SCREEN_` env prefix) and uses dependencies for validation and auth (`require_key`, `require_admin`). It warns that CPU-bound work gains nothing from `async` or threads because of the GIL, so the screening routes are plain `def` and scale with uvicorn worker processes. It also recommends overriding app dependencies in tests (`create_app(settings)`). |
| [fastapi/full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template) | 46,433 | MIT | It uses a CI job that builds and smoke-tests the Docker image, and environment-variable configuration with secrets kept out of the image. |

## What I did differently

- Both watchman and yente report a score but not how the cutoff was chosen for a given customer base. This project chooses thresholds on one half of the list, measures on the other, and states the false-review rate on real non-sanctioned names.
- A name that is empty after normalisation returns review (`unscreenable`), never clear.
- The reload is a single immutable snapshot swap, and a test runs it under concurrent traffic.
