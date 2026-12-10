from io import BytesIO

from PIL import Image


def png_image():
    buffer = BytesIO()
    Image.new("RGB", (2, 2), color="blue").save(buffer, format="PNG")
    return buffer.getvalue()


async def test_profile_requires_authentication(client):
    profile = await client.get("/api/v1/users/me")
    update = await client.patch("/api/v1/users/me", json={"full_name": "Updated User"})
    assert profile.status_code == 401
    assert update.status_code == 401


async def test_profile_update_trims_fields_and_validates(authenticated_client):
    updated = await authenticated_client.patch(
        "/api/v1/users/me",
        json={
            "full_name": "  Updated User  ",
            "gender": "  female  ",
            "country": "  United States  ",
            "date_of_birth": "1990-01-02",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["full_name"] == "Updated User"
    assert updated.json()["gender"] == "female"
    assert updated.json()["country"] == "United States"
    assert "phone" not in updated.json()
    assert updated.json()["date_of_birth"] == "1990-01-02"
    assert "password_hash" not in updated.json()

    invalid = await authenticated_client.patch("/api/v1/users/me", json={"full_name": "x"})
    assert invalid.status_code == 422


async def test_profile_picture_lifecycle(authenticated_client, client):
    image = png_image()
    uploaded = await authenticated_client.put(
        "/api/v1/users/me/profile-picture",
        files={"image": ("profile.png", image, "image/png")},
    )
    assert uploaded.status_code == 200
    assert uploaded.json()["profile_picture_url"] == "/api/v1/users/me/profile-picture"

    picture = await authenticated_client.get("/api/v1/users/me/profile-picture")
    assert picture.status_code == 200
    assert picture.content == image
    assert picture.headers["content-type"] == "image/png"

    await client.post(
        "/api/v1/auth/register",
        json={"email": "picture-other@example.com", "password": "StrongPass123!", "full_name": "Other User"},
    )
    other_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "picture-other@example.com", "password": "StrongPass123!"},
    )
    other_picture = await client.get(
        "/api/v1/users/me/profile-picture",
        headers={"Authorization": f"Bearer {other_login.json()['access_token']}"},
    )
    assert other_picture.status_code == 404

    removed = await authenticated_client.delete("/api/v1/users/me/profile-picture")
    missing = await authenticated_client.get("/api/v1/users/me/profile-picture")
    assert removed.status_code == 200
    assert missing.status_code == 404


async def test_profile_picture_rejects_invalid_uploads(authenticated_client):
    wrong_type = await authenticated_client.put(
        "/api/v1/users/me/profile-picture",
        files={"image": ("profile.gif", b"gif-data", "image/gif")},
    )
    invalid_image = await authenticated_client.put(
        "/api/v1/users/me/profile-picture",
        files={"image": ("profile.png", b"not-a-png", "image/png")},
    )
    assert wrong_type.status_code == 415
    assert invalid_image.status_code == 422
