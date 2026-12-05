def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "model_loaded" in body


def test_register_and_login(client):
    resp = client.post(
        "/auth/register",
        json={"email": "newuser@example.com", "password": "hunter2hunter2", "name": "New User"},
    )
    assert resp.status_code == 200
    assert "access_token" in resp.json()

    resp = client.post(
        "/auth/login",
        data={"username": "newuser@example.com", "password": "hunter2hunter2"},
    )
    assert resp.status_code == 200


def test_register_duplicate_email_rejected(client):
    payload = {"email": "dupe@example.com", "password": "hunter2hunter2", "name": "Dupe"}
    client.post("/auth/register", json=payload)
    resp = client.post("/auth/register", json=payload)
    assert resp.status_code == 400


def test_predict_live_requires_auth(client, zero_features):
    resp = client.post("/predict/live", json={"features": zero_features, "src_ip": "9.9.9.9"})
    assert resp.status_code == 401
    resp = client.post("/predict/live/batch", json=[{"features": zero_features}])
    assert resp.status_code == 401


def test_predict_live_persists_with_auth(client, auth_headers, zero_features):
    resp = client.post(
        "/predict/live",
        json={"features": zero_features, "src_ip": "9.9.9.9"},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["processed"] == 1


def test_stats_requires_auth(client):
    resp = client.get("/stats")
    assert resp.status_code == 401


def test_stats_after_prediction(client, auth_headers, zero_features):
    client.post(
        "/predict/live",
        json={"features": zero_features, "src_ip": "9.9.9.8"},
        headers=auth_headers,
    )
    resp = client.get("/stats", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_flows"] >= 1


def test_capture_status_reports_bpf_filter(client, auth_headers):
    resp = client.get("/capture/status", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert "bpf_filter" in body
    assert "tcp port" in body["bpf_filter"]
    assert "last_error" in body


def test_requests_log_records_http_traffic(client, auth_headers):
    client.get("/health")
    resp = client.get("/requests/logs", headers=auth_headers)
    assert resp.status_code == 200
    paths = [r["path"] for r in resp.json()]
    assert "/capture/status" in paths or "/auth/register" in paths
    # /health is intentionally excluded from request logging (noisy polling path)
    assert "/health" not in paths


def test_batch_routes_reject_oversized_batches(client, auth_headers, zero_features):
    from models import MAX_BATCH_FLOWS
    too_many = MAX_BATCH_FLOWS + 1
    resp = client.post(
        "/predict/live/batch", json=[{"features": zero_features}] * too_many, headers=auth_headers
    )
    assert resp.status_code == 422
    resp = client.post(
        "/predict/batch", json={"flows": [zero_features] * too_many}, headers=auth_headers
    )
    assert resp.status_code == 422


def test_live_batch_ingests_with_auth(client, auth_headers, zero_features):
    resp = client.post(
        "/predict/live/batch", json=[{"features": zero_features}] * 3, headers=auth_headers
    )
    assert resp.status_code == 200
    assert resp.json()["processed"] == 3


def test_cors_allows_configured_origin_only(client):
    ok = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.get("/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in bad.headers


def test_logs_after_id_returns_only_newer_rows(client, auth_headers, zero_features):
    for ip in ("7.7.7.1", "7.7.7.2"):
        client.post("/predict/live", json={"features": zero_features, "src_ip": ip},
                    headers=auth_headers)
    newest = client.get("/logs?limit=2", headers=auth_headers).json()
    assert newest[0]["id"] > newest[1]["id"]
    after = client.get(f"/logs?after_id={newest[1]['id']}", headers=auth_headers).json()
    assert [r["id"] for r in after] == [newest[0]["id"]]
    assert client.get(f"/logs?after_id={newest[0]['id']}", headers=auth_headers).json() == []


def test_set_monitored_ports_updates_filter(client, auth_headers, monkeypatch):
    import main
    monkeypatch.setattr(main.settings, "MONITORED_PORTS", [8000])
    monkeypatch.setattr(main.packet_capture, "bpf_filter", "tcp port 8000")
    resp = client.put("/capture/ports", json={"ports": [8080, 8000, 8080]}, headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json() == {"monitored_ports": [8000, 8080],
                           "bpf_filter": "tcp port 8000 or tcp port 8080"}
    status = client.get("/capture/status", headers=auth_headers).json()
    assert status["monitored_ports"] == [8000, 8080]


def test_set_monitored_ports_validation_and_auth(client, auth_headers, monkeypatch):
    import main
    monkeypatch.setattr(main.settings, "MONITORED_PORTS", [8000])
    assert client.put("/capture/ports", json={"ports": [8000]}).status_code == 401
    for bad in ([], [0], [70000], list(range(1, 22))):
        resp = client.put("/capture/ports", json={"ports": bad}, headers=auth_headers)
        assert resp.status_code == 422, bad
    monkeypatch.setattr(main.packet_capture, "is_running", lambda: True)
    resp = client.put("/capture/ports", json={"ports": [9000]}, headers=auth_headers)
    assert resp.status_code == 409
    assert main.settings.MONITORED_PORTS == [8000]


def test_unhandled_errors_do_not_leak_details(auth_headers, monkeypatch):
    from fastapi.testclient import TestClient
    import main

    def boom(*args, **kwargs):
        raise RuntimeError("secret path C:/internal/db.sqlite")
    monkeypatch.setattr(main.packet_capture, "get_interfaces", boom)
    with TestClient(main.app, raise_server_exceptions=False) as c:
        resp = c.get("/capture/status", headers=auth_headers)
    assert resp.status_code == 500
    assert resp.json() == {"detail": "Internal server error"}
    assert "secret" not in resp.text
