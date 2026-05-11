import uuid

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_register_login_me_refresh() -> None:
    suffix = uuid.uuid4().hex[:12]
    email = f"user_{suffix}@example.com"
    password = "securepass1"

    r = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": "Test User",
        },
    )
    assert r.status_code == 201
    reg = r.json()
    assert reg["user"]["email"] == email
    assert "access_token" in reg and "refresh_token" in reg

    r2 = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert r2.status_code == 200
    tokens = r2.json()
    access = tokens["access_token"]

    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == email

    refresh = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refresh.status_code == 200
    new_access = refresh.json()["access_token"]

    me2 = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert me2.status_code == 200


def test_register_duplicate_email() -> None:
    suffix = uuid.uuid4().hex[:12]
    email = f"dup_{suffix}@example.com"
    body = {"email": email, "password": "securepass1", "full_name": "A"}
    assert client.post("/api/v1/auth/register", json=body).status_code == 201
    assert client.post("/api/v1/auth/register", json=body).status_code == 409
