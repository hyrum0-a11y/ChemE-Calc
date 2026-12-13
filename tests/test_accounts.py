from fastapi.testclient import TestClient

from app.auth import hash_password, verify_password
from app.main import app

PW = "correct horse"


def signup(c, username="rum", password=PW):
    return c.post("/api/auth/signup", json={"username": username, "password": password})


def test_password_hashing():
    h = hash_password(PW)
    assert h.startswith("scrypt$") and PW not in h
    assert verify_password(PW, h)
    assert not verify_password("wrong password", h)
    assert not verify_password(PW, "garbage")
    assert hash_password(PW) != h  # salted


def test_first_signup_is_admin_and_signed_in(client):
    assert client.get("/api/auth/me").json() == {"user": None, "signup_open": True}
    r = signup(client)
    assert r.status_code == 201
    assert r.json()["user"]["is_admin"] is True
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
    assert client.get("/api/auth/me").json()["user"]["username"] == "rum"


def test_signup_closed_after_first_account(client, monkeypatch):
    signup(client)
    other = TestClient(app, base_url="https://testserver")
    assert other.get("/api/auth/me").json()["signup_open"] is False
    assert signup(other, "friend").status_code == 403
    monkeypatch.setenv("ALLOW_SIGNUP", "true")
    assert signup(other, "friend").status_code == 201
    assert other.get("/api/auth/me").json()["user"]["is_admin"] is False


def test_signup_validation(client, monkeypatch):
    assert signup(client, "x").status_code == 422
    assert signup(client, "has space").status_code == 422
    assert signup(client, password="short").status_code == 422
    signup(client)
    monkeypatch.setenv("ALLOW_SIGNUP", "1")
    assert signup(client, "RUM").status_code == 409  # usernames are case-insensitive


def test_login_logout(client):
    signup(client)
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").json()["user"] is None
    assert client.post("/api/auth/login", json={"username": "rum", "password": "nope nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "Rum", "password": PW}).status_code == 200
    assert client.get("/api/auth/me").json()["user"]["username"] == "rum"


def test_logout_invalidates_the_session_token(client):
    signup(client)
    token = client.cookies.get("cheme_session")
    client.post("/api/auth/logout")
    stale = TestClient(app, base_url="https://testserver", cookies={"cheme_session": token})
    assert stale.get("/api/auth/me").json()["user"] is None


def test_failed_logins_are_throttled(client):
    signup(client)
    for _ in range(10):
        client.post("/api/auth/login", json={"username": "rum", "password": "wrong pass"})
    r = client.post("/api/auth/login", json={"username": "rum", "password": PW})
    assert r.status_code == 429


def test_change_password(client):
    signup(client)
    bad = client.post("/api/auth/password", json={"current_password": "nope", "new_password": "new password"})
    assert bad.status_code == 401
    ok = client.post("/api/auth/password", json={"current_password": PW, "new_password": "new password"})
    assert ok.status_code == 200
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"username": "rum", "password": "new password"}).status_code == 200
