from httpx import AsyncClient

from app.services.storage import storage
from tests.helpers import image_bytes


async def test_get_and_update_profile(authenticated_client: AsyncClient):
    profile = await authenticated_client.get("/api/v1/users/me")
    assert profile.status_code == 200
    assert profile.json()["email"] == "user@example.com"

    updated = await authenticated_client.patch(
        "/api/v1/users/me",
        json={
            "full_name": "Updated User",
            "gender": "non-binary",
            "country": "Canada",
            "date_of_birth": "1998-04-23",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["full_name"] == "Updated User"
    assert updated.json()["gender"] == "non-binary"
    assert updated.json()["country"] == "Canada"
    assert "phone" not in updated.json()
    assert updated.json()["date_of_birth"] == "1998-04-23"


async def test_profile_validation_and_unknown_fields(authenticated_client: AsyncClient):
    assert (
        await authenticated_client.patch("/api/v1/users/me", json={"full_name": "X"})
    ).status_code == 422
    # Pydantic currently ignores additive client fields; they must never mutate protected data.
    response = await authenticated_client.patch(
        "/api/v1/users/me", json={"email": "attacker@example.com", "is_active": False}
    )
    assert response.status_code == 200
    assert response.json()["email"] == "user@example.com"


async def test_profile_picture_lifecycle(authenticated_client: AsyncClient):
    missing = await authenticated_client.get("/api/v1/users/me/profile-picture")
    assert missing.status_code == 404

    uploaded = await authenticated_client.put(
        "/api/v1/users/me/profile-picture",
        files={"image": ("avatar.png", image_bytes(), "image/png")},
    )
    assert uploaded.status_code == 200
    assert uploaded.json()["profile_picture_url"] == "/api/v1/users/me/profile-picture"

    fetched = await authenticated_client.get("/api/v1/users/me/profile-picture")
    assert fetched.status_code == 200
    assert fetched.headers["content-type"].startswith("image/png")
    assert fetched.content == image_bytes()

    removed = await authenticated_client.delete("/api/v1/users/me/profile-picture")
    assert removed.status_code == 200
    assert not any(path.is_file() for path in storage.root.rglob("*"))
    assert (await authenticated_client.get("/api/v1/users/me/profile-picture")).status_code == 404


async def test_replacing_picture_removes_old_private_file(authenticated_client: AsyncClient):
    first = image_bytes(size=(8, 8))
    second = image_bytes(size=(10, 10))
    await authenticated_client.put(
        "/api/v1/users/me/profile-picture", files={"image": ("first.png", first, "image/png")}
    )
    old_files = list(storage.root.rglob("*.png"))
    assert len(old_files) == 1
    await authenticated_client.put(
        "/api/v1/users/me/profile-picture", files={"image": ("second.png", second, "image/png")}
    )
    assert not old_files[0].exists()
    assert len(list(storage.root.rglob("*.png"))) == 1


async def test_upload_rejects_bad_type_invalid_content_and_oversize(
    authenticated_client: AsyncClient, monkeypatch
):
    bad_type = await authenticated_client.put(
        "/api/v1/users/me/profile-picture",
        files={"image": ("avatar.gif", b"GIF89a", "image/gif")},
    )
    assert bad_type.status_code == 415

    invalid = await authenticated_client.put(
        "/api/v1/users/me/profile-picture",
        files={"image": ("avatar.png", b"not-an-image", "image/png")},
    )
    assert invalid.status_code == 422

    disguised = await authenticated_client.put(
        "/api/v1/users/me/profile-picture",
        files={"image": ("avatar.jpg", image_bytes(), "image/jpeg")},
    )
    assert disguised.status_code == 422

    from app.core.config import settings

    monkeypatch.setattr(settings, "max_upload_bytes", 16)
    too_large = await authenticated_client.put(
        "/api/v1/users/me/profile-picture",
        files={"image": ("avatar.png", image_bytes(), "image/png")},
    )
    assert too_large.status_code == 413
