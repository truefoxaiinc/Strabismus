import os
import shutil
<<<<<<< HEAD
from collections.abc import AsyncIterator
from pathlib import Path

os.environ["APP_ENV"] = "testing"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./.test-artifacts/pytest.db"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-at-least-32-characters-long"
os.environ["UPLOAD_DIR"] = ".test-artifacts/uploads"
os.environ["ALLOWED_ORIGINS"] = "http://localhost:3000,https://app.example.com"
os.environ["SCREENING_UPLOAD_ENABLED"] = "false"
=======
import uuid
from pathlib import Path

os.environ.update(
    {
        "APP_ENV": "testing",
        "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
        "SECRET_KEY": "test-secret-key-that-is-long-enough",
        "SCREENING_UPLOAD_ENABLED": "false",
    }
)
>>>>>>> 5bba50d (Add API automation tests and CI)

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.db.base import Base
from app.db.session import engine
from app.main import app
<<<<<<< HEAD
from app.services.rate_limit import _buckets
from app.services.storage import storage

TEST_ROOT = Path(".test-artifacts")


@pytest.fixture(autouse=True)
def isolated_process_state(monkeypatch: pytest.MonkeyPatch):
    _buckets.clear()
    monkeypatch.setattr(settings, "screening_upload_enabled", False)
    monkeypatch.setattr(settings, "max_upload_bytes", 8 * 1024 * 1024)
    shutil.rmtree(storage.root, ignore_errors=True)
    storage.root.mkdir(parents=True, exist_ok=True, mode=0o700)
    yield
    _buckets.clear()
    shutil.rmtree(storage.root, ignore_errors=True)


@pytest_asyncio.fixture(autouse=True)
async def database() -> AsyncIterator[None]:
    TEST_ROOT.mkdir(exist_ok=True)
=======
from app.services import rate_limit
from app.services.storage import storage


@pytest_asyncio.fixture(autouse=True)
async def database(monkeypatch):
    upload_root = Path(__file__).resolve().parent.parent / "test-uploads" / uuid.uuid4().hex
    upload_root.mkdir(parents=True)
    rate_limit._buckets.clear()
    monkeypatch.setattr(storage, "root", upload_root)
>>>>>>> 5bba50d (Add API automation tests and CI)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    try:
        yield
    finally:
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.drop_all)
            await engine.dispose()
        finally:
            shutil.rmtree(upload_root)


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as api:
        yield api


@pytest.fixture
def user_payload() -> dict[str, str]:
    return {
        "email": "user@example.com",
        "password": "StrongPass123!",
        "full_name": "Test User",
    }


@pytest_asyncio.fixture
async def tokens(client: AsyncClient, user_payload: dict[str, str]) -> dict:
    created = await client.post("/api/v1/auth/register", json=user_payload)
    assert created.status_code == 201, created.text
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": user_payload["email"], "password": user_payload["password"]},
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest_asyncio.fixture
async def authenticated_client(client: AsyncClient, tokens: dict) -> AsyncClient:
    client.headers["Authorization"] = f"Bearer {tokens['access_token']}"
    return client


@pytest_asyncio.fixture
async def second_user_headers(client: AsyncClient) -> dict[str, str]:
    payload = {
        "email": "other@example.com",
        "password": "OtherStrong123!",
        "full_name": "Other User",
    }
    assert (await client.post("/api/v1/auth/register", json=payload)).status_code == 201
    login = await client.post(
        "/api/v1/auth/login", json={"email": payload["email"], "password": payload["password"]}
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def pytest_sessionfinish(session, exitstatus):
    if TEST_ROOT.exists():
        shutil.rmtree(TEST_ROOT, ignore_errors=True)
