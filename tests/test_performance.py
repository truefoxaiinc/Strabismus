import time

import pytest
from httpx import AsyncClient

from tests.helpers import result_payload


@pytest.mark.performance
async def test_health_latency_smoke_budget(client: AsyncClient):
    started = time.perf_counter()
    responses = [await client.get("/health") for _ in range(100)]
    elapsed = time.perf_counter() - started
    assert all(response.status_code == 200 for response in responses)
    assert elapsed < 5.0


@pytest.mark.performance
async def test_authenticated_history_latency_smoke_budget(authenticated_client: AsyncClient):
    for index in range(25):
        response = await authenticated_client.post(
            "/api/v1/results", json=result_payload(dx=float(index))
        )
        assert response.status_code == 201

    started = time.perf_counter()
    responses = [await authenticated_client.get("/api/v1/results?page_size=25") for _ in range(30)]
    elapsed = time.perf_counter() - started
    assert all(response.status_code == 200 for response in responses)
    assert elapsed < 8.0
