async def test_register_login_and_profile(client):
    created = await client.post(
        "/api/v1/auth/register",
        json={"email": "hello@example.com", "password": "StrongPass123!", "full_name": "Hello User"},
    )
    assert created.status_code == 201
    assert "password" not in created.text

    duplicate = await client.post(
        "/api/v1/auth/register",
        json={"email": "hello@example.com", "password": "StrongPass123!", "full_name": "Hello User"},
    )
    assert duplicate.status_code == 409

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "hello@example.com", "password": "StrongPass123!"},
    )
    assert login.status_code == 200
    assert login.json()["token_type"] == "bearer"

    profile = await client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    )
    assert profile.status_code == 200
    assert profile.json()["email"] == "hello@example.com"


async def test_forgot_password_does_not_reveal_account(client):
    missing = await client.post("/api/v1/auth/forgot-password", json={"email": "missing@example.com"})
    assert missing.status_code == 200
    assert "If the account exists" in missing.json()["message"]
