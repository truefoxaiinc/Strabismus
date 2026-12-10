from unittest.mock import MagicMock, patch

import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.models.result import AlignmentStatus, DeviationType


@pytest.mark.asyncio
async def test_analyze_screening_disabled_by_default(
    authenticated_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "screening_upload_enabled", False)
    resp = await authenticated_client.post(
        "/api/v1/images/screening/analyze",
        files={"image": ("eye.jpg", b"fake-jpeg-bytes", "image/jpeg")},
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_analyze_screening_creates_result(
    authenticated_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "screening_upload_enabled", True)
    mock_analyzer = MagicMock()
    mock_analyzer.analyze_bytes.return_value = {
        "status": AlignmentStatus.POSSIBLE_MISALIGNMENT,
        "deviation_type": DeviationType.HORIZONTAL,
        "subtype": "esotropia",
        "affected_eye": "left",
        "dx": 0.1623,
        "dy": 0.0351,
        "confidence": 0.8186,
        "image_quality": "acceptable",
        "requires_professional_review": True,
        "algorithm_version": "biomedclip-mediapipe-v1.0",
        "details": {
            "filename": "eye.jpg",
            "eye_locator": "MediaPipe FaceLandmarker",
            "prediction": "POSITIVE",
            "is_positive": True,
            "needs_review": False,
            "ensemble_prob": 0.8186,
            "binary_threshold": 0.4,
            "horiz_guardrail": 0.13,
            "observation": "possible eye misalignment observed",
        },
    }
    with patch("app.api.routes.images.get_analyzer", return_value=mock_analyzer):
        resp = await authenticated_client.post(
            "/api/v1/images/screening/analyze",
            files={"image": ("eye.jpg", b"\xff\xd8\xff\xe0test", "image/jpeg")},
        )
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "possible_misalignment"
    assert body["deviation_type"] == "horizontal"
    assert body["requires_professional_review"] is True
    assert body["details"]["prediction"] == "POSITIVE"
    assert body["details"]["needs_review"] is False