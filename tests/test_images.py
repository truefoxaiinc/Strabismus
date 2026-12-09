<<<<<<< HEAD
from datetime import datetime

from httpx import AsyncClient

from app.core.config import settings
from tests.helpers import image_bytes


async def test_screening_upload_is_private_by_default(authenticated_client: AsyncClient):
    response = await authenticated_client.post(
        "/api/v1/images/screening",
        files={"image": ("eye.jpg", image_bytes("JPEG"), "image/jpeg")},
    )
    assert response.status_code == 403
    assert "on-device" in response.json()["detail"]


async def test_enabled_screening_upload_returns_private_metadata(
    authenticated_client: AsyncClient, monkeypatch
):
    monkeypatch.setattr(settings, "screening_upload_enabled", True)
    response = await authenticated_client.post(
        "/api/v1/images/screening",
        files={"image": ("eye.webp", image_bytes("WEBP"), "image/webp")},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["purpose"] == "screening"
    assert body["content_type"] == "image/webp"
    assert body["byte_size"] > 0
    assert datetime.fromisoformat(body["expires_at"]) > datetime.fromisoformat(body["created_at"])
    assert "storage" not in response.text.lower()
    assert "sha256" not in body


async def test_screening_upload_requires_authentication(client: AsyncClient, monkeypatch):
    monkeypatch.setattr(settings, "screening_upload_enabled", True)
    response = await client.post(
        "/api/v1/images/screening",
        files={"image": ("eye.png", image_bytes(), "image/png")},
    )
    assert response.status_code == 401
=======
from io import BytesIO

from PIL import Image

from app.core.config import settings


async def test_screening_upload_returns_expiring_private_asset(authenticated_client, monkeypatch):
    buffer = BytesIO()
    Image.new("RGB", (2, 2), color="blue").save(buffer, format="PNG")
    monkeypatch.setattr(settings, "screening_upload_enabled", True)

    response = await authenticated_client.post(
        "/api/v1/images/screening",
        files={"image": ("screening.png", buffer.getvalue(), "image/png")},
    )

    assert response.status_code == 201
    assert response.json()["purpose"] == "screening"
    assert response.json()["content_type"] == "image/png"
    assert response.json()["byte_size"] == len(buffer.getvalue())
    assert response.json()["expires_at"] is not None
>>>>>>> 5bba50d (Add API automation tests and CI)
