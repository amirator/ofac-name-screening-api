import json

from conftest import ADMIN, KEY, H


def test_health_needs_no_key(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok" and r.json()["list_id"]


def test_missing_and_wrong_key(client):
    assert client.post("/screen", json={"name": "x y"}).status_code == 401
    r = client.post("/screen", json={"name": "x y"}, headers={"X-API-Key": "nope"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
    assert client.get("/list-version").status_code == 401


def test_screen_block_exact(client):
    r = client.post("/screen", json={"name": "Banco Nacional de Cuba"}, headers=H)
    body = r.json()
    assert r.status_code == 200
    assert body["decision"] == "block" and body["rule"] == "exact" and body["score"] == 100
    m = body["matches"][0]
    assert m["ent_num"] == 306 and m["programs"] == ["CUBA"] and m["address_countries"]
    assert body["list_version"]["list_id"] and body["thresholds"]["review"] < body["thresholds"]["block"]


def test_screen_clear_unrelated(client):
    body = client.post("/screen", json={"name": "Fulton County Library Friends"}, headers=H).json()
    assert body["decision"] == "clear"


def test_review_band(client):
    th = client.get("/list-version", headers=H).json()["thresholds"]
    body = client.post("/screen", json={"name": "Banco Nacionl Cuba"}, headers=H).json()
    assert th["review"] <= body["score"] < th["block"] and body["decision"] == "review"


def test_type_filter_and_max_matches(client):
    body = client.post("/screen", json={"name": "Banco Nacional de Cuba", "type": "individual"}, headers=H).json()
    assert all(m["sdn_type"] == "individual" for m in body["matches"])
    body = client.post("/screen", json={"name": "Banco Nacional de Cuba", "max_matches": 2}, headers=H).json()
    assert len(body["matches"]) <= 2


def test_validation_errors(client):
    for payload in ({}, {"name": ""}, {"name": "a" * 301}, {"name": "ok", "extra": 1},
                    {"name": "ok", "type": "ship"}, {"name": "ok", "max_matches": 0},
                    {"name": "ok", "max_matches": True}, {"name": "ok", "max_matches": "3"}, {"name": 123}):
        r = client.post("/screen", json=payload, headers=H)
        assert r.status_code == 422, payload
        assert r.json()["error"]["code"] == "invalid_request"


def test_unscreenable_name_goes_to_review_not_clear(client):
    for name in ("...", "   ", "\u0378"):
        body = client.post("/screen", json={"name": name}, headers=H).json()
        assert body["decision"] == "review" and body["rule"] == "unscreenable"


def test_body_too_large(client):
    r = client.post("/screen", content=b"{" + b" " * 1_100_000 + b"}", headers={**H, "content-type": "application/json"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "body_too_large"


def test_body_too_large_without_content_length(client):
    def gen():
        for _ in range(12):
            yield b" " * 100_000

    r = client.post("/screen", content=gen(), headers={**H, "content-type": "application/json"})
    assert r.status_code == 413


def test_batch(client):
    items = [{"id": "v1", "name": "Banco Nacional de Cuba"}, {"id": "v2", "name": "Fulton County Library Friends"},
             {"id": "v3", "name": "Banco Nacionl Cuba"}]
    body = client.post("/screen/batch", json={"items": items}, headers=H).json()
    assert [r["id"] for r in body["results"]] == ["v1", "v2", "v3"]
    assert body["counts"] == {"block": 1, "clear": 1, "review": 1}


def test_batch_limits(client):
    assert client.post("/screen/batch", json={"items": []}, headers=H).status_code == 422
    big = [{"id": str(i), "name": "abc def"} for i in range(1001)]
    assert client.post("/screen/batch", json={"items": big}, headers=H).status_code == 422
    bad = [{"id": "1", "name": "ok name"}, {"id": "2", "name": ""}]
    assert client.post("/screen/batch", json={"items": bad}, headers=H).status_code == 422


def test_list_version_stamp(client):
    v = client.get("/list-version", headers=H).json()
    assert v["entities"] == 300 and v["ofac_folder_date"] == "2026-12-01"
    assert set(v["file_sha256"]) == {"sdn.csv", "alt.csv", "add.csv"}


def test_reload_needs_admin_key(client):
    assert client.post("/admin/reload", headers=H).status_code == 401
    assert client.post("/admin/reload", headers={"X-API-Key": ADMIN}).status_code == 200


def test_audit_log_one_line_per_decision_without_key(client, settings):
    client.post("/screen", json={"name": "Banco Nacional de Cuba"}, headers=H)
    client.post("/screen/batch", json={"items": [{"id": "a", "name": "x y z"}, {"id": "b", "name": "p q r"}]}, headers=H)
    client.app.state.audit.close()
    lines = [json.loads(x) for x in settings.audit_log.read_text().splitlines()]
    assert len(lines) == 3
    assert {"ts_utc", "request_id", "decision", "score", "rule", "list_id", "thresholds", "key_id"} <= set(lines[0])
    assert KEY not in settings.audit_log.read_text()
    assert lines[1]["request_id"] == lines[2]["request_id"] and lines[1]["item_id"] == "a"


def test_service_refuses_to_start_without_keys(settings):
    import pytest
    from fastapi.testclient import TestClient

    from screening.api import create_app

    settings.api_keys = ""
    with pytest.raises(RuntimeError):
        with TestClient(create_app(settings)):
            pass
