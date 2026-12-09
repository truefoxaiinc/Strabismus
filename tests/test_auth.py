from datetime import timedelta
from uuid import UUID

from httpx import AsyncClient

from app.core.security import create_token, decode_token


async def test_register_normalizes_email_and_hides_sensitive_fields(client: AsyncClient):
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "USER@Example.COM", "password": "StrongPass123!", "full_name": "Test User"},
    )
    assert response.status_code == 201
    assert response.json()["email"] == "user@example.com"
    assert "password" not in response.text.lower()


async def test_registration_rejects_duplicate_email_case_insensitively(client: AsyncClient, user_payload):
    assert (await client.post("/api/v1/auth/register", json=user_payload)).status_code == 201
    user_payload["email"] = user_payload["email"].upper()
    response = await client.post("/api/v1/auth/register", json=user_payload)
    assert response.status_code == 409


async def test_registration_validation(client: AsyncClient):
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-email", "password": "short", "full_name": "X"},
    )
    assert response.status_code == 422


async def test_login_success_and_generic_failure(client: AsyncClient, user_payload):
    await client.post("/api/v1/auth/register", json=user_payload)
    success = await client.post(
        "/api/v1/auth/login",
        json={"email": user_payload["email"], "password": user_payload["password"]},
    )
    assert success.status_code == 200
    assert success.json()["token_type"] == "bearer"
    assert success.json()["access_token"] != success.json()["refresh_token"]

    wrong_password = await client.post(
        "/api/v1/auth/login", json={"email": user_payload["email"], "password": "WrongPassword!"}
    )
    unknown_user = await client.post(
        "/api/v1/auth/login", json={"email": "missing@example.com", "password": "WrongPassword!"}
    )
    assert wrong_password.status_code == unknown_user.status_code == 401
    assert wrong_password.json() == unknown_user.json()


async def test_refresh_accepts_only_refresh_tokens(client: AsyncClient, tokens: dict):
    refreshed = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"] != tokens["access_token"]

    rejected = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert rejected.status_code == 401


async def test_protected_routes_reject_missing_malformed_and_wrong_type_tokens(
    client: AsyncClient, tokens: dict
):
    assert (await client.get("/api/v1/users/me")).status_code == 401
    assert (
        await client.get("/api/v1/users/me", headers={"Authorization": "Bearer not-a-jwt"})
    ).status_code == 401
    response = await client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"}
    )
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


async def test_expired_access_token_is_rejected(client: AsyncClient, tokens: dict):
    subject = UUID(decode_token(tokens["access_token"], "access")["sub"])
    expired = create_token(subject, "access", timedelta(seconds=-1))
    response = await client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {expired}"}
    )
    assert response.status_code == 401


async def test_forgot_password_does_not_reveal_account(client: AsyncClient, user_payload):
    await client.post("/api/v1/auth/register", json=user_payload)
    existing = await client.post("/api/v1/auth/forgot-password", json={"email": user_payload["email"]})
    missing = await client.post("/api/v1/auth/forgot-password", json={"email": "missing@example.com"})
<<<<<<< HEAD
    assert existing.status_code == missing.status_code == 200
    assert existing.json() == missing.json()


async def test_password_reset_is_single_use_and_changes_login(
    client: AsyncClient, user_payload, monkeypatch
):
    captured: dict[str, str] = {}

    async def capture_reset(email: str, token: str) -> None:
        captured.update(email=email, token=token)

    monkeypatch.setattr("app.api.routes.auth.send_password_reset", capture_reset)
    await client.post("/api/v1/auth/register", json=user_payload)
    forgot = await client.post("/api/v1/auth/forgot-password", json={"email": user_payload["email"]})
    assert forgot.status_code == 200
    assert captured["email"] == user_payload["email"]

    reset_payload = {"token": captured["token"], "new_password": "NewStrongPass456!"}
    assert (await client.post("/api/v1/auth/reset-password", json=reset_payload)).status_code == 200
    assert (await client.post("/api/v1/auth/reset-password", json=reset_payload)).status_code == 400
    assert (
        await client.post(
            "/api/v1/auth/login",
            json={"email": user_payload["email"], "password": user_payload["password"]},
        )
    ).status_code == 401
    assert (
        await client.post(
            "/api/v1/auth/login",
            json={"email": user_payload["email"], "password": "NewStrongPass456!"},
        )
    ).status_code == 200


async def test_invalid_reset_token_is_rejected(client: AsyncClient):
    response = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": "invalid", "new_password": "NewStrongPass456!"},
    )
    assert response.status_code == 400


async def test_login_rate_limit(client: AsyncClient):
    payload = {"email": "missing@example.com", "password": "WrongPassword!"}
    for _ in range(8):
        assert (await client.post("/api/v1/auth/login", json=payload)).status_code == 401
    assert (await client.post("/api/v1/auth/login", json=payload)).status_code == 429
=======
    assert missing.status_code == 200
    assert "If the account exists" in missing.json()["message"]


async def test_auth_validation_and_invalid_login(client):
    invalid_registration = await client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-email", "password": "short", "full_name": "A"},
    )
    assert invalid_registration.status_code == 422

    invalid_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "missing@example.com", "password": "WrongPassword123!"},
    )
    assert invalid_login.status_code == 401


async def test_refresh_rejects_access_token_and_issues_new_tokens(client):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "refresh@example.com", "password": "StrongPass123!", "full_name": "Refresh User"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "refresh@example.com", "password": "StrongPass123!"},
    )
    tokens = login.json()

    refreshed = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"] != tokens["access_token"]

    invalid_refresh = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["access_token"]},
    )
    assert invalid_refresh.status_code == 401


async def test_password_reset_token_is_single_use(client, monkeypatch):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "reset@example.com", "password": "StrongPass123!", "full_name": "Reset User"},
    )
    reset_tokens = []

    async def capture_reset_token(email, token):
        reset_tokens.append(token)

    monkeypatch.setattr("app.api.routes.auth.send_password_reset", capture_reset_token)
    response = await client.post("/api/v1/auth/forgot-password", json={"email": "reset@example.com"})
    assert response.status_code == 200
    assert len(reset_tokens) == 1

    reset = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_tokens[0], "new_password": "NewStrongPass123!"},
    )
    assert reset.status_code == 200

    replay = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_tokens[0], "new_password": "AnotherStrongPass123!"},
    )
    assert replay.status_code == 400

    old_password = await client.post(
        "/api/v1/auth/login",
        json={"email": "reset@example.com", "password": "StrongPass123!"},
    )
    new_password = await client.post(
        "/api/v1/auth/login",
        json={"email": "reset@example.com", "password": "NewStrongPass123!"},
    )
    assert old_password.status_code == 401
    assert new_password.status_code == 200
>>>>>>> 5bba50d (Add API automation tests and CI)
