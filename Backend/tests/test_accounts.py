"""Sign-up rules, the admin role and the login rate limit."""

import pytest
from sqlalchemy import create_engine, inspect

import database
from config import settings
from database import User


def _register(client, email, invite=None):
    body = {"email": email, "password": "a-good-password", "name": "X"}
    if invite is not None:
        body["invite_code"] = invite
    return client.post("/auth/register", json=body)


@pytest.fixture
def closed_signup(monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_OPEN_REGISTRATION", False)
    monkeypatch.setattr(settings, "INVITE_CODE", "")


@pytest.fixture
def empty_users(db_session):
    db_session.query(User).delete()
    db_session.commit()


def test_first_account_becomes_admin_then_signup_closes(client, closed_signup, empty_users):
    first = _register(client, "first-admin@example.com")
    assert first.status_code == 200
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {first.json()['access_token']}"})
    assert me.json()["is_admin"] is True

    second = _register(client, "second@example.com")
    assert second.status_code == 403
    assert "closed" in second.json()["detail"]


def test_invite_code_allows_non_admin_signup(client, closed_signup, empty_users, monkeypatch):
    _register(client, "owner@example.com")
    monkeypatch.setattr(settings, "INVITE_CODE", "lab-2026")

    assert _register(client, "guest@example.com", invite="wrong").status_code == 403
    ok = _register(client, "guest@example.com", invite="lab-2026")
    assert ok.status_code == 200
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {ok.json()['access_token']}"})
    assert me.json()["is_admin"] is False


def test_open_registration_creates_viewers(client, empty_users, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_OPEN_REGISTRATION", True)
    _register(client, "admin-open@example.com")
    resp = _register(client, "viewer-open@example.com")
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {resp.json()['access_token']}"})
    assert me.json()["is_admin"] is False


def test_short_password_rejected(client):
    resp = client.post("/auth/register", json={"email": "s@example.com", "password": "123", "name": "S"})
    assert resp.status_code == 422


@pytest.mark.parametrize("method,path,kwargs", [
    ("post", "/capture/start", {}),
    ("post", "/capture/stop", {}),
    ("put", "/capture/ports", {"json": {"ports": [8000]}}),
    ("delete", "/logs/benign", {}),
    ("post", "/predict/live/batch", {"json": []}),
])
def test_viewers_cannot_use_admin_routes(client, viewer_headers, method, path, kwargs):
    resp = getattr(client, method)(path, headers=viewer_headers, **kwargs)
    assert resp.status_code == 403
    assert resp.json()["detail"] == "Only an admin can do this"


def test_viewers_can_still_read(client, viewer_headers):
    for path in ["/stats", "/logs", "/capture/status", "/requests/logs"]:
        assert client.get(path, headers=viewer_headers).status_code == 200, path


def test_admin_can_use_admin_routes(client, auth_headers):
    assert client.delete("/logs/benign", headers=auth_headers).status_code == 200
    assert client.post("/capture/stop", headers=auth_headers).status_code == 200


def test_repeated_failed_logins_are_rate_limited(client, monkeypatch):
    monkeypatch.setattr(settings, "LOGIN_MAX_FAILURES", 3)
    _register(client, "limited@example.com")
    bad = {"username": "limited@example.com", "password": "nope-nope"}
    for _ in range(3):
        assert client.post("/auth/login", data=bad).status_code == 401
    blocked = client.post("/auth/login", data=bad)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
    # Even the right password is refused while blocked.
    good = {"username": "limited@example.com", "password": "a-good-password"}
    assert client.post("/auth/login", data=good).status_code == 429


def test_successful_login_clears_failures(client, monkeypatch):
    monkeypatch.setattr(settings, "LOGIN_MAX_FAILURES", 3)
    _register(client, "clears@example.com")
    bad = {"username": "clears@example.com", "password": "nope-nope"}
    good = {"username": "clears@example.com", "password": "a-good-password"}
    for _ in range(2):
        client.post("/auth/login", data=bad)
    assert client.post("/auth/login", data=good).status_code == 200
    for _ in range(2):
        assert client.post("/auth/login", data=bad).status_code == 401


def test_migration_promotes_oldest_user_in_old_database(tmp_path, monkeypatch):
    old = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with old.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR NOT NULL, "
            "email VARCHAR NOT NULL UNIQUE, hashed_password VARCHAR NOT NULL, "
            "created_at DATETIME, is_active BOOLEAN)"
        )
        conn.exec_driver_sql(
            "INSERT INTO users (name, email, hashed_password) VALUES "
            "('A', 'a@example.com', 'x'), ('B', 'b@example.com', 'x')"
        )
    monkeypatch.setattr(database, "engine", old)
    monkeypatch.setattr(database.SessionLocal, "kw", {**database.SessionLocal.kw, "bind": old})

    database.init_db()

    assert "is_admin" in {c["name"] for c in inspect(old).get_columns("users")}
    with old.connect() as conn:
        rows = conn.exec_driver_sql("SELECT email, is_admin FROM users ORDER BY id").fetchall()
    assert [(e, bool(a)) for e, a in rows] == [("a@example.com", True), ("b@example.com", False)]
