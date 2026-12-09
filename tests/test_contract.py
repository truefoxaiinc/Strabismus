from httpx import AsyncClient


async def test_openapi_exposes_every_supported_api(client: AsyncClient):
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    expected = {
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/auth/refresh",
        "/api/v1/auth/forgot-password",
        "/api/v1/auth/reset-password",
        "/api/v1/users/me",
        "/api/v1/users/me/profile-picture",
        "/api/v1/images/screening",
        "/api/v1/results",
        "/api/v1/results/latest",
        "/api/v1/results/{result_id}",
        "/health",
        "/ready",
    }
    assert expected <= set(paths)


async def test_openapi_declares_bearer_auth_for_private_routes(client: AsyncClient):
    schema = (await client.get("/openapi.json")).json()
    assert schema["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"
    assert schema["paths"]["/api/v1/users/me"]["get"]["security"] == [{"HTTPBearer": []}]
