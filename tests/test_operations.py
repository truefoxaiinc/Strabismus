from httpx import AsyncClient


async def test_health_and_readiness(client: AsyncClient):
    assert (await client.get("/health")).json() == {"status": "healthy"}
    ready = await client.get("/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready"}


async def test_security_headers_and_request_id(client: AsyncClient):
    supplied = await client.get("/health", headers={"X-Request-ID": "trace-123"})
    generated = await client.get("/health")
    assert supplied.headers["x-request-id"] == "trace-123"
    assert generated.headers["x-request-id"]
    assert supplied.headers["x-content-type-options"] == "nosniff"
    assert supplied.headers["x-frame-options"] == "DENY"
    assert supplied.headers["referrer-policy"] == "no-referrer"
    assert supplied.headers["cache-control"] == "no-store"


async def test_cors_allows_configured_origin_only(client: AsyncClient):
    allowed = await client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": "https://app.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    denied = await client.options(
        "/api/v1/auth/login",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert allowed.headers["access-control-allow-origin"] == "https://app.example.com"
    assert "access-control-allow-origin" not in denied.headers
