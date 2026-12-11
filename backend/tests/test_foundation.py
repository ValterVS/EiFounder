import json
from datetime import timedelta
from uuid import uuid4

from conftest import HEADERS, PASSWORD
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text

from eifounder.config import SESSION_COOKIE
from eifounder.db import SessionLocal, engine
from eifounder.main import app
from eifounder.models import SessionRecord, User
from eifounder.security import digest, now

AUTH = "/api/v1/auth"
BUSINESSES = "/api/v1/businesses"
DETAILS = {"name": "Ateliê", "objective": "Validar a demanda", "description": "Contexto inicial"}


def create_business(client, **kwargs):
    payload = {"journey": "discovery", "objective": "Validar a demanda"} | kwargs
    response = client.post(BUSINESSES, json=payload)
    assert response.status_code == 201, response.json()
    return response.json()


def test_postgresql_schema_is_migrated(client):
    assert client.get("/api/v1/health").json() == {"status": "ok"}
    assert engine.dialect.name == "postgresql"
    assert {"sessions", "users", "businesses", "auth_attempts"} <= set(
        inspect(engine).get_table_names()
    )
    with engine.connect() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == "0001"


def test_registration_login_rotation_and_logout(client, register):
    email, response = register(client)
    assert response.json()["locale"] == "pt-BR"
    assert set(response.json()) == {"id", "email", "locale"}
    cookie = response.headers["set-cookie"].lower()
    for attribute in ("httponly", "secure", "samesite=lax", "path=/", "max-age="):
        assert attribute in cookie
    assert response.headers["cache-control"] == "no-store"

    first = client.cookies[SESSION_COOKIE]
    with SessionLocal() as db:
        assert db.get(SessionRecord, first) is None
        assert db.get(SessionRecord, digest(first)) is not None
        user = db.scalar(select(User).where(User.email == email))
        assert user.password_hash.startswith("$argon2id$")
        assert PASSWORD not in user.password_hash

    invalid = client.post(f"{AUTH}/login", json={"email": email, "password": "incorrect"})
    absent = client.post(
        f"{AUTH}/login", json={"email": f"{uuid4().hex}@example.com", "password": "incorrect"}
    )
    assert invalid.status_code == absent.status_code == 401
    assert invalid.json() == absent.json() == {"detail": "invalid_credentials"}

    login = client.post(f"{AUTH}/login", json={"email": email.upper(), "password": PASSWORD})
    assert login.status_code == 200
    second = client.cookies[SESSION_COOKIE]
    assert second != first
    assert client.get(f"{AUTH}/me").json()["email"] == email
    with SessionLocal() as db:
        assert db.get(SessionRecord, digest(first)) is None
    assert client.post(f"{AUTH}/logout", json={}).status_code == 204
    with TestClient(app, base_url="https://testserver") as replay:
        for token in (first, second, "a" * 43):
            result = replay.get(f"{AUTH}/me", headers={"Cookie": f"{SESSION_COOKIE}={token}"})
            assert result.status_code == 401


def test_expired_session_and_unauthenticated_endpoints(client, register):
    business_id = uuid4()
    for method, path, data in [
        ("GET", BUSINESSES, None),
        ("POST", BUSINESSES, {"journey": "idea", "objective": "Validar"}),
        ("GET", f"{BUSINESSES}/{business_id}", None),
        ("PATCH", f"{BUSINESSES}/{business_id}", DETAILS),
        ("POST", f"{BUSINESSES}/{business_id}/archive", {}),
        ("POST", f"{BUSINESSES}/{business_id}/restore", {}),
        ("POST", f"{BUSINESSES}/{business_id}/open", {}),
        ("PATCH", f"{AUTH}/preferences", {"locale": "en"}),
    ]:
        assert client.request(method, path, json=data).status_code == 401

    register(client)
    with SessionLocal.begin() as db:
        record = db.get(SessionRecord, digest(client.cookies[SESSION_COOKIE]))
        record.expires_at = now() - timedelta(seconds=1)
    assert client.get(BUSINESSES).status_code == 401
    assert client.get(f"{AUTH}/me").status_code == 401


def test_business_lifecycle_and_account_preference(client, register):
    email, _ = register(client)
    new = create_business(client)
    path = f"{BUSINESSES}/{new['id']}"
    assert new["name"] == "Negócio sem nome"
    assert new["archived_at"] is None
    assert "owner_id" not in new
    assert client.get(path).json() == new
    assert client.post(f"{path}/open", json={}).status_code == 204
    assert client.get(BUSINESSES).json()["resume_id"] == new["id"]
    changed = client.patch(path, json=DETAILS)
    assert changed.status_code == 200
    assert changed.json()["name"] == DETAILS["name"]
    assert changed.json()["updated_at"] > new["updated_at"]

    archive = client.post(f"{path}/archive", json={}).json()
    assert archive["archived_at"]
    assert client.post(f"{path}/archive", json={}).json() == archive
    assert client.patch(path, json=DETAILS).status_code == 409
    assert client.get(BUSINESSES).json()["resume_id"] is None
    restore = client.post(f"{path}/restore", json={}).json()
    assert restore["archived_at"] is None
    assert client.post(f"{path}/restore", json={}).json() == restore
    assert restore["objective"] == DETAILS["objective"]

    assert client.patch(f"{AUTH}/preferences", json={"locale": "en"}).json()["locale"] == "en"
    client.post(f"{AUTH}/logout", json={})
    assert (
        client.post(f"{AUTH}/login", json={"email": email, "password": PASSWORD}).json()["locale"]
        == "en"
    )
    assert client.get(path).json()["objective"] == DETAILS["objective"]


def test_ownership_for_every_business_operation(client, register):
    register(client)
    first = create_business(client, name="Privado A")
    path = f"{BUSINESSES}/{first['id']}"
    with TestClient(app, base_url="https://testserver", headers=HEADERS) as other:
        register(other)
        second = create_business(other, name="Privado B")
        for method, suffix, data in [
            ("GET", "", None),
            ("PATCH", "", DETAILS),
            ("POST", "/archive", {}),
            ("POST", "/open", {}),
        ]:
            denial = other.request(method, f"{path}{suffix}", json=data)
            assert denial.status_code == 404
            assert denial.json() == {"detail": "business_not_found"}

        assert client.post(f"{path}/archive", json={}).status_code == 200
        assert other.post(f"{path}/restore", json={}).status_code == 404
        assert [item["id"] for item in other.get(BUSINESSES).json()["businesses"]] == [second["id"]]
        assert [item["id"] for item in client.get(BUSINESSES).json()["businesses"]] == [first["id"]]
        assert client.get(path).json()["name"] == "Privado A"
        assert client.get(path).json()["archived_at"] is not None


def test_payload_validation_and_csrf(client, register):
    register(client)
    business = create_business(client)
    for invalid in [
        {"journey": "unknown", "objective": "Idea"},
        {"journey": "idea", "objective": "   "},
        {"journey": "idea", "objective": "x" * 601},
        {"journey": "idea", "objective": "x\x00"},
        {"journey": "idea", "objective": "x\ud800"},
        {"journey": "idea", "objective": "Idea", "owner_id": str(uuid4())},
    ]:
        response = client.post(
            BUSINESSES, content=json.dumps(invalid), headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 422
        assert response.json() == {"detail": "invalid_input"}
    assert (
        client.patch(
            f"{BUSINESSES}/{business['id']}", json=DETAILS | {"owner_id": str(uuid4())}
        ).status_code
        == 422
    )
    assert client.get(f"{BUSINESSES}/not-a-uuid").status_code == 422
    assert client.patch(f"{AUTH}/preferences", json={"locale": "fr"}).status_code == 422

    with TestClient(app, base_url="https://testserver", cookies=client.cookies) as other:
        assert other.post(f"{AUTH}/logout", json={}).status_code == 403
    assert (
        client.post(f"{AUTH}/logout", json={}, headers={"Sec-Fetch-Site": "cross-site"}).status_code
        == 403
    )
    assert client.post(f"{AUTH}/logout", data={"x": "1"}).status_code == 415
    assert client.post(BUSINESSES, json={"description": "x" * 17000}).status_code == 413
    assert client.get(f"{AUTH}/me").status_code == 200


def test_basic_rate_limit(client):
    email = f"{uuid4().hex}@example.com"
    payload = {"email": email, "password": "wrong password"}
    for _ in range(8):
        assert client.post(f"{AUTH}/login", json=payload).status_code == 401
    assert client.post(f"{AUTH}/login", json=payload).status_code == 429
