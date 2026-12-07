"""FastAPI app: POST /screen, POST /screen/batch, GET /list-version, GET /health, POST /admin/reload.

Run locally:  SCREEN_API_KEYS=dev-local-key uvicorn screening.api:app --app-dir src
"""

import hmac
import time
import uuid
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import __version__
from .audit import AuditLog, key_id
from .config import Settings
from .service import ListState, screen_one

MAX_NAME = 300

# ---------------------------------------------------------------- models
SdnType = Literal["any", "individual", "entity", "vessel", "aircraft"]
Decision = Literal["clear", "review", "block"]


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody


class ScreenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={
        "examples": [{"name": "Banco Nacional de Cuba", "type": "any", "max_matches": 3}]})

    name: str = Field(min_length=1, max_length=MAX_NAME, description=(
        "Vendor or person name as entered. A name with no letters or digits left after "
        "normalisation cannot be screened and is returned as 'review' (rule 'unscreenable'), never 'clear'."))
    type: SdnType = Field("any", description="Only return SDN entries of this type.")
    max_matches: int = Field(5, ge=1, le=20)

    @field_validator("max_matches", mode="before")
    @classmethod
    def no_bool_or_text(cls, v):
        # JSON Schema "integer" allows 1.0 but not true or "3"; Pydantic's lax mode would accept both.
        if isinstance(v, (bool, str)):
            raise ValueError("max_matches must be an integer")
        return v


class BatchItem(ScreenRequest):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=64, description="Your reference for this row.")


class BatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[BatchItem] = Field(min_length=1, max_length=1000)


class Match(BaseModel):
    ent_num: int = Field(description="OFAC SDN entry number")
    sdn_name: str
    matched_name: str = Field(description="The primary name or alias that matched")
    name_type: str = Field(description="primary, aka, fka or nka")
    sdn_type: str
    programs: list[str]
    address_countries: list[str]
    score: float
    rule: str


class ListVersionRef(BaseModel):
    list_id: str
    ofac_folder_date: str | None


class ThresholdsOut(BaseModel):
    review: float
    block: float


class ScreenResult(BaseModel):
    decision: Decision
    score: float
    rule: str
    normalised: str
    matches: list[Match]


class ScreenResponse(ScreenResult):
    request_id: str
    list_version: ListVersionRef
    thresholds: ThresholdsOut


class BatchResult(ScreenResult):
    id: str


class BatchResponse(BaseModel):
    request_id: str
    list_version: ListVersionRef
    thresholds: ThresholdsOut
    counts: dict[str, int]
    results: list[BatchResult]


class ListVersion(BaseModel):
    list: str
    list_id: str
    file_sha256: dict[str, str]
    ofac_folder_date: str | None
    downloaded_at_utc: str | None
    entities: int
    names: int
    loaded_at_utc: str
    load_seconds: float
    thresholds: ThresholdsOut
    thresholds_source: str


class Health(BaseModel):
    status: Literal["ok", "loading"]
    version: str
    list_id: str | None


# ---------------------------------------------------------------- errors
class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def _err(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


ERR = {400: {"model": ErrorResponse, "description": "Body is not valid JSON"},
       401: {"model": ErrorResponse, "description": "Missing or invalid X-API-Key"},
       413: {"model": ErrorResponse, "description": "Request body too large"},
       422: {"model": ErrorResponse, "description": "Invalid request"},
       503: {"model": ErrorResponse, "description": "Sanctions list not loaded"}}


class BodyLimit:
    """Reject bodies over the limit with 413, whether or not Content-Length is sent."""

    def __init__(self, app: ASGIApp, max_bytes: int):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        for k, v in scope.get("headers", []):
            if k == b"content-length" and v.isdigit() and int(v) > self.max_bytes:
                return await _err(413, "body_too_large", f"Body over {self.max_bytes} bytes")(scope, receive, send)
        if any(k == b"content-length" for k, _ in scope.get("headers", [])):
            return await self.app(scope, receive, send)
        # No Content-Length (chunked): buffer up to the limit, then replay to the app.
        chunks, seen, more = [], 0, True
        while more:
            msg = await receive()
            if msg["type"] != "http.request":
                break
            chunks.append(msg.get("body", b""))
            seen += len(chunks[-1])
            more = msg.get("more_body", False)
            if seen > self.max_bytes:
                return await _err(413, "body_too_large", f"Body over {self.max_bytes} bytes")(scope, receive, send)
        body, sent = b"".join(chunks), False

        async def replay() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


# ---------------------------------------------------------------- app
def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    state = ListState()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not settings.key_set():
            raise RuntimeError("Set SCREEN_API_KEYS (comma-separated) before starting the service.")
        state.load(settings.data_dir, settings.thresholds_path, settings.top_k)
        app.state.audit = AuditLog(settings.audit_log)
        yield
        app.state.audit.close()

    app = FastAPI(
        title="OFAC SDN Name-Screening API",
        version=__version__,
        description=(
            "Screens a vendor or person name against the US Treasury OFAC SDN list (sdn.csv, alt.csv, "
            "add.csv) and returns clear, review or block with the matched entry, score and rule. "
            "Portfolio project by Amir Khan. Not legal sanctions compliance; a 'clear' does not mean "
            "a person or company is not sanctioned."),
        lifespan=lifespan,
        license_info={"name": "MIT"},
    )
    app.state.list_state = state
    app.state.settings = settings
    app.add_middleware(BodyLimit, max_bytes=settings.max_body_bytes)

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return _err(exc.status, exc.code, exc.message)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException):
        code = {400: "bad_request", 404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        resp = _err(exc.status_code, code, str(exc.detail))
        resp.headers.update(getattr(exc, "headers", None) or {})
        return resp

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc", []))
        return _err(422, "invalid_request", f"{loc}: {first.get('msg', 'invalid')}")

    def require_key(x_api_key: Annotated[str | None, Header()] = None) -> str:
        if not x_api_key or not any(hmac.compare_digest(x_api_key, k) for k in settings.key_set()):
            raise ApiError(401, "unauthorized", "Missing or invalid X-API-Key header")
        return x_api_key

    def require_admin(x_api_key: Annotated[str | None, Header()] = None) -> str:
        keys = settings.key_set(admin=True)
        if not x_api_key or not keys or not any(hmac.compare_digest(x_api_key, k) for k in keys):
            raise ApiError(401, "unauthorized", "This route needs an admin X-API-Key")
        return x_api_key

    def snapshot():
        snap = state.snapshot
        if snap is None:
            raise ApiError(503, "list_not_loaded", "Sanctions list not loaded yet")
        return snap

    def refs(snap) -> tuple[dict, dict]:
        return ({"list_id": snap.list_id, "ofac_folder_date": snap.matcher.version.get("ofac_folder_date")},
                {"review": snap.thresholds.review, "block": snap.thresholds.block})

    def audit(request: Request, rec: dict) -> None:
        request.app.state.audit.write(rec)

    @app.get("/health", response_model=Health, tags=["ops"])
    def health() -> dict:
        snap = state.snapshot
        return {"status": "ok" if snap else "loading", "version": __version__,
                "list_id": snap.list_id if snap else None}

    @app.get("/list-version", response_model=ListVersion, responses={k: ERR[k] for k in (401, 503)}, tags=["ops"])
    def list_version(_: Annotated[str, Depends(require_key)]) -> dict:
        snap = snapshot()
        return {**snap.matcher.version, "loaded_at_utc": snap.loaded_at_utc, "load_seconds": snap.load_seconds,
                "thresholds": refs(snap)[1], "thresholds_source": snap.thresholds.source}

    @app.post("/screen", response_model=ScreenResponse, responses=ERR, tags=["screening"])
    def screen(body: ScreenRequest, request: Request, key: Annotated[str, Depends(require_key)]) -> dict:
        t0 = time.perf_counter()
        snap = snapshot()
        res = screen_one(snap, body.name, body.type, body.max_matches)
        rid = uuid.uuid4().hex
        lv, th = refs(snap)
        audit(request, {"request_id": rid, "endpoint": "/screen", "key_id": key_id(key), "name": body.name,
                        "normalised": res["normalised"], "type_filter": body.type, "decision": res["decision"],
                        "score": res["score"], "rule": res["rule"],
                        "top_ent_num": res["matches"][0]["ent_num"] if res["matches"] else None,
                        "list_id": lv["list_id"], "thresholds": th,
                        "latency_ms": round((time.perf_counter() - t0) * 1000, 3)})
        return {**res, "request_id": rid, "list_version": lv, "thresholds": th}

    @app.post("/screen/batch", response_model=BatchResponse, responses=ERR, tags=["screening"])
    def screen_batch(body: BatchRequest, request: Request, key: Annotated[str, Depends(require_key)]) -> dict:
        if len(body.items) > settings.max_batch:
            raise ApiError(413, "batch_too_large", f"At most {settings.max_batch} items per batch")
        snap = snapshot()  # one snapshot for the whole batch
        rid = uuid.uuid4().hex
        lv, th = refs(snap)
        results, counts = [], {"clear": 0, "review": 0, "block": 0}
        for item in body.items:
            t0 = time.perf_counter()
            res = screen_one(snap, item.name, item.type, item.max_matches)
            counts[res["decision"]] += 1
            results.append({"id": item.id, **res})
            audit(request, {"request_id": rid, "endpoint": "/screen/batch", "item_id": item.id,
                            "key_id": key_id(key), "name": item.name, "normalised": res["normalised"],
                            "type_filter": item.type, "decision": res["decision"], "score": res["score"],
                            "rule": res["rule"],
                            "top_ent_num": res["matches"][0]["ent_num"] if res["matches"] else None,
                            "list_id": lv["list_id"], "thresholds": th,
                            "latency_ms": round((time.perf_counter() - t0) * 1000, 3)})
        return {"request_id": rid, "list_version": lv, "thresholds": th, "counts": counts, "results": results}

    @app.post("/admin/reload", response_model=ListVersion, responses={k: ERR[k] for k in (401, 503)}, tags=["ops"])
    def reload(_: Annotated[str, Depends(require_admin)]) -> dict:
        """Re-read the list files from the configured data directory and swap them in.
        In-flight requests finish on the old snapshot; the path is operator config, not API input."""
        snap = state.load(settings.data_dir, settings.thresholds_path, settings.top_k)
        return {**snap.matcher.version, "loaded_at_utc": snap.loaded_at_utc, "load_seconds": snap.load_seconds,
                "thresholds": refs(snap)[1], "thresholds_source": snap.thresholds.source}

    return app


def _default_app() -> FastAPI:
    return create_app()


app = _default_app()
