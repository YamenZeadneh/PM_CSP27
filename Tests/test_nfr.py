"""NFR regression tests; run on SQLite and PostgreSQL."""
from Backend import main
from conftest import H, make_user

def test_readiness_and_security_headers(client):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["referrer-policy"] == "no-referrer"

def test_readiness_reports_db_failure(client, monkeypatch):
    class Broken:
        def connect(self):
            raise RuntimeError("database unavailable")
    monkeypatch.setattr(main, "engine", Broken())
    r = client.get("/healthz")
    assert r.status_code == 503 and "database unavailable" not in r.text

def test_sensitive_responses_not_cacheable(client, engine):
    make_user(engine, "customer@uni.edu", balance=1000)
    for path in ("/me", "/wallet/history", "/orders/mine", "/notifications/ready"):
        r = client.get(path, headers=H("customer@uni.edu"))
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"

def test_privacy_notice_and_no_public_schema(client):
    assert client.get("/privacy.html").status_code == 200
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/docs").status_code == 404

def test_validation_errors_do_not_return_auth_input(client):
    private_value = "synthetic-private-login-value"
    response = client.post("/auth/demo/login", json={
        "email": "student1@uni.edu",
        "password": {"unexpected": private_value},
    })
    assert response.status_code == 422
    assert private_value not in response.text
    error, = response.json()["detail"]
    assert error["loc"] == ["body", "password"]
    assert set(error) == {"loc", "msg", "type"}
