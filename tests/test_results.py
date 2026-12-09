async def test_result_creation_and_history(authenticated_client):
    payload = {
        "status": "orthotropic",
        "deviation_type": "none",
        "dx": 1.0,
        "dy": 1.0,
        "confidence": 0.93,
        "image_quality": "acceptable",
        "requires_professional_review": False,
        "algorithm_version": "mobile-1.0.0",
        "details": {"source": "on_device"},
    }
    created = await authenticated_client.post("/api/v1/results", json=payload)
    assert created.status_code == 201, created.text

    latest = await authenticated_client.get("/api/v1/results/latest")
    assert latest.status_code == 200
    assert latest.json()["id"] == created.json()["id"]

    history = await authenticated_client.get("/api/v1/results?page=1&page_size=10")
    assert history.status_code == 200
    assert history.json()["meta"]["total"] == 1
    assert len(history.json()["items"]) == 1


async def test_screening_upload_is_private_by_default(authenticated_client):
    response = await authenticated_client.post(
        "/api/v1/images/screening",
        files={"image": ("eye.jpg", b"not-uploaded", "image/jpeg")},
    )
    assert response.status_code == 403
