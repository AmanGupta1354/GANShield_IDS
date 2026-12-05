from datetime import timedelta

from jose import jwt

from auth import create_access_token
from config import settings

EMAIL = "auth-edge@example.com"
PASSWORD = "a-strong-password"


def _register(client, email=EMAIL, password=PASSWORD):
    client.post("/auth/register", json={"email": email, "password": password, "name": "Edge"})


def _login(client, email=EMAIL, password=PASSWORD):
    return client.post("/auth/login", data={"username": email, "password": password})


def _me(client, token):
    return client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})


def test_me_with_valid_token(client):
    _register(client)
    resp = _me(client, _login(client).json()["access_token"])
    assert resp.status_code == 200
    assert resp.json() == {"email": EMAIL, "name": "Edge", "is_admin": False}


def test_wrong_password_and_unknown_email_rejected(client):
    _register(client)
    for email, password in [(EMAIL, "wrong-password"), ("nobody@example.com", PASSWORD)]:
        resp = _login(client, email, password)
        assert resp.status_code == 401
        assert resp.json()["detail"] == "Incorrect email or password"


def test_expired_token_rejected(client):
    _register(client)
    token = create_access_token({"sub": EMAIL}, expires_delta=timedelta(seconds=-1))
    assert _me(client, token).status_code == 401


def test_token_signed_with_other_key_rejected(client):
    _register(client)
    forged = jwt.encode({"sub": EMAIL}, "not-the-server-key", algorithm=settings.ALGORITHM)
    assert _me(client, forged).status_code == 401


def test_token_without_subject_or_for_unknown_user_rejected(client):
    assert _me(client, create_access_token({"role": "admin"})).status_code == 401
    assert _me(client, create_access_token({"sub": "ghost@example.com"})).status_code == 401


def test_malformed_or_missing_token_rejected(client):
    assert _me(client, "not-a-jwt").status_code == 401
    assert client.get("/auth/me").status_code == 401


def test_passwords_longer_than_bcrypt_limit_still_verify(client):
    long_pw = "é" * 50  # 100 bytes in UTF-8, past bcrypt's 72-byte limit
    _register(client, "long-pw@example.com", long_pw)
    assert _login(client, "long-pw@example.com", long_pw).status_code == 200
