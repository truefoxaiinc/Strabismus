from httpx import AsyncClient

from app.core.config import settings
from tests.helpers import image_bytes, result_payload


async def test_empty_result_history_and_latest(authenticated_client: AsyncClient):
    history = await authenticated_client.get("/api/v1/results")
    assert history.status_code == 200
    assert history.json() == {
        "items": [],
        "meta": {"page": 1, "page_size": 20, "total": 0, "pages": 0},
    }
    assert (await authenticated_client.get("/api/v1/results/latest")).status_code == 404


async def test_result_create_get_latest_and_history(authenticated_client: AsyncClient):
    first = await authenticated_client.post("/api/v1/results", json=result_payload(dx=1.0))
    second = await authenticated_client.post("/api/v1/results", json=result_payload(dx=5.0))
    assert first.status_code == second.status_code == 201

    fetched = await authenticated_client.get(f"/api/v1/results/{first.json()['id']}")
    latest = await authenticated_client.get("/api/v1/results/latest")
    history = await authenticated_client.get("/api/v1/results?page=1&page_size=1")
    assert fetched.status_code == 200
    assert latest.json()["id"] == second.json()["id"]
    assert history.json()["meta"] == {"page": 1, "page_size": 1, "total": 2, "pages": 2}
    assert history.json()["items"][0]["id"] == second.json()["id"]


async def test_result_validation_boundaries(authenticated_client: AsyncClient):
    assert (
        await authenticated_client.post("/api/v1/results", json=result_payload(confidence=0.0))
    ).status_code == 201
    assert (
        await authenticated_client.post("/api/v1/results", json=result_payload(confidence=1.0))
    ).status_code == 201
    assert (
        await authenticated_client.post("/api/v1/results", json=result_payload(confidence=1.01))
    ).status_code == 422
    assert (
        await authenticated_client.post("/api/v1/results", json=result_payload(status="invented"))
    ).status_code == 422
    assert (await authenticated_client.get("/api/v1/results?page=0")).status_code == 422
    assert (await authenticated_client.get("/api/v1/results?page_size=101")).status_code == 422


async def test_results_are_strictly_isolated_between_users(
    authenticated_client: AsyncClient, second_user_headers: dict[str, str]
):
    created = await authenticated_client.post("/api/v1/results", json=result_payload())
    result_id = created.json()["id"]
    assert (
        await authenticated_client.get(f"/api/v1/results/{result_id}", headers=second_user_headers)
    ).status_code == 404
    other_history = await authenticated_client.get("/api/v1/results", headers=second_user_headers)
    assert other_history.json()["meta"]["total"] == 0


async def test_result_can_reference_only_owners_screening_image(
    authenticated_client: AsyncClient, second_user_headers: dict[str, str], monkeypatch
):
    monkeypatch.setattr(settings, "screening_upload_enabled", True)
    upload = await authenticated_client.post(
        "/api/v1/images/screening",
        files={"image": ("eye.png", image_bytes(), "image/png")},
    )
    assert upload.status_code == 201
    image_id = upload.json()["id"]
    own = await authenticated_client.post("/api/v1/results", json=result_payload(image_id=image_id))
    assert own.status_code == 201
    other = await authenticated_client.post(
        "/api/v1/results", json=result_payload(image_id=image_id), headers=second_user_headers
    )
    assert other.status_code == 404


async def test_invalid_result_uuid_returns_validation_error(authenticated_client: AsyncClient):
    assert (await authenticated_client.get("/api/v1/results/not-a-uuid")).status_code == 422
