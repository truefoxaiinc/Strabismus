import os

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./pytest.db"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough"
os.environ["UPLOAD_DIR"] = "test-uploads"

import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db.base import Base
from app.db.session import engine
from app.main import app


@pytest_asyncio.fixture(autouse=True)
async def database():
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:
        yield api


@pytest_asyncio.fixture
async def authenticated_client(client):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "user@example.com", "password": "StrongPass123!", "full_name": "Test User"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": "StrongPass123!"},
    )
    client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    return client
