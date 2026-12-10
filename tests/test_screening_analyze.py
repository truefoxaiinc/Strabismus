from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import pytest
import torch
from httpx import AsyncClient

from app.core.config import settings
from app.models.result import AlignmentStatus, DeviationType
from app.services.eye_alignment_ml import EyeAlignmentAnalyzer, _detect_pupil_and_clr


def _make_jpeg_bytes(width: int = 240, height: int = 240) -> bytes:
    img = np.full((height, width, 3), 180, dtype=np.uint8)
    cv2.circle(img, (80, 110), 12, (20, 20, 20), -1)
    cv2.circle(img, (82, 108), 3, (255, 255, 255), -1)
    cv2.circle(img, (160, 110), 12, (20, 20, 20), -1)
    cv2.circle(img, (162, 108), 3, (255, 255, 255), -1)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def _build_fake_landmarks(l_iris_x: float = 0.35, l_iris_y: float = 0.45) -> list[SimpleNamespace]:
    lms = [SimpleNamespace(x=0.5, y=0.5) for _ in range(478)]
    # Left eye outer (33), inner (133), top (159), bottom (145), iris (468)
    lms[33] = SimpleNamespace(x=0.30, y=0.45)
    lms[133] = SimpleNamespace(x=0.40, y=0.45)
    lms[159] = SimpleNamespace(x=0.35, y=0.42)
    lms[145] = SimpleNamespace(x=0.35, y=0.48)
    lms[468] = SimpleNamespace(x=l_iris_x, y=l_iris_y)
    # Right eye inner (362), outer (263), top (386), bottom (374), iris (473)
    lms[362] = SimpleNamespace(x=0.60, y=0.45)
    lms[263] = SimpleNamespace(x=0.70, y=0.45)
    lms[386] = SimpleNamespace(x=0.65, y=0.42)
    lms[374] = SimpleNamespace(x=0.65, y=0.48)
    lms[473] = SimpleNamespace(x=0.65, y=0.45)
    return lms


def _build_mocked_analyzer(tmp_path: Path, prob_val: float = 0.15) -> EyeAlignmentAnalyzer:
    task_file = tmp_path / "face_landmarker.task"
    model_file = tmp_path / "ensemble.joblib"
    task_file.write_bytes(b"dummy-task")
    model_file.write_bytes(b"dummy-joblib")

    fake_pipe = MagicMock()
    fake_pipe.predict_proba.return_value = np.array([[1.0 - prob_val, prob_val]])
    fake_geo_sc = MagicMock()
    fake_geo_sc.transform.side_effect = lambda x: x
    fake_clf = MagicMock()
    fake_clf.predict_proba.return_value = np.array([[1.0 - prob_val, prob_val]])

    fake_artifact = {
        "binary_threshold": 0.40,
        "clinical_guardrail_horiz_asym": 0.130,
        "clinical_guardrail_vert_asym": 0.140,
        "fold_bundles": [
            {
                "pair_pipe": fake_pipe,
                "face_pipe": fake_pipe,
                "geo_sc": fake_geo_sc,
                "et": fake_clf,
                "rf": fake_clf,
                "gb": fake_clf,
                "lr": fake_clf,
            }
        ],
    }

    fake_clip = MagicMock()
    fake_clip.to.return_value = fake_clip
    fake_clip.eval.return_value = fake_clip
    fake_clip.encode_image.return_value = torch.ones((1, 512), dtype=torch.float32)

    with (
        patch("app.services.eye_alignment_ml.mp_python.BaseOptions"),
        patch("app.services.eye_alignment_ml.mp_vision.FaceLandmarkerOptions"),
        patch("app.services.eye_alignment_ml.mp_vision.FaceLandmarker.create_from_options") as mock_lm,
        patch(
            "app.services.eye_alignment_ml.open_clip.create_model_and_transforms",
            return_value=(fake_clip, None, lambda img: torch.zeros((3, 224, 224))),
        ),
        patch("app.services.eye_alignment_ml.joblib.load", return_value=fake_artifact),
    ):
        mock_lm.return_value = MagicMock()
        return EyeAlignmentAnalyzer(task_path=task_file, model_path=model_file)


def test_detect_pupil_and_clr_branches() -> None:
    assert _detect_pupil_and_clr(None) == (None, None)
    assert _detect_pupil_and_clr(np.empty((0, 0, 3), dtype=np.uint8)) == (None, None)

    eye = np.full((60, 80, 3), 90, dtype=np.uint8)
    cv2.circle(eye, (40, 30), 8, (15, 15, 15), -1)
    cv2.circle(eye, (42, 28), 2, (240, 240, 240), -1)
    pupil, clr = _detect_pupil_and_clr(eye)
    assert pupil is not None and clr is not None


def test_analyzer_init_missing_files(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        EyeAlignmentAnalyzer(task_path=tmp_path / "missing.task", model_path=tmp_path / "m.joblib")
    task_file = tmp_path / "present.task"
    task_file.write_bytes(b"ok")
    with pytest.raises(FileNotFoundError):
        EyeAlignmentAnalyzer(task_path=task_file, model_path=tmp_path / "missing.joblib")


def test_analyzer_orthotropic_and_misalignment_paths(tmp_path: Path) -> None:
    raw_jpeg = _make_jpeg_bytes()

    # 1. Orthotropic with MediaPipe landmarks
    analyzer_neg = _build_mocked_analyzer(tmp_path, prob_val=0.12)
    analyzer_neg.landmarker.detect.return_value = SimpleNamespace(
        face_landmarks=[_build_fake_landmarks(l_iris_x=0.35, l_iris_y=0.45)]
    )
    res_neg = analyzer_neg.analyze_bytes(raw_jpeg, "normal.jpg")
    assert res_neg["status"] == AlignmentStatus.ORTHOTROPIC
    assert res_neg["deviation_type"] == DeviationType.NONE
    assert res_neg["details"]["observation"] == "no eye misalignment observed"

    # 2. Horizontal exotropia via guardrail
    analyzer_neg.landmarker.detect.return_value = SimpleNamespace(
        face_landmarks=[_build_fake_landmarks(l_iris_x=0.32, l_iris_y=0.45)]
    )
    res_exo = analyzer_neg.analyze_bytes(raw_jpeg, "exo.jpg")
    assert res_exo["status"] == AlignmentStatus.POSSIBLE_MISALIGNMENT
    assert res_exo["deviation_type"] == DeviationType.HORIZONTAL
    assert res_exo["subtype"] == "exotropia"

    # 3. Vertical misalignment via vertical guardrail
    analyzer_neg.landmarker.detect.return_value = SimpleNamespace(
        face_landmarks=[_build_fake_landmarks(l_iris_x=0.35, l_iris_y=0.475)]
    )
    res_vert = analyzer_neg.analyze_bytes(raw_jpeg, "vert.jpg")
    assert res_vert["status"] == AlignmentStatus.POSSIBLE_MISALIGNMENT
    assert res_vert["deviation_type"] == DeviationType.VERTICAL

    # 4. Fallback crop path when no face landmarks are detected + high ensemble prob
    analyzer_pos = _build_mocked_analyzer(tmp_path, prob_val=0.88)
    analyzer_pos.landmarker.detect.return_value = SimpleNamespace(face_landmarks=[])
    res_fb = analyzer_pos.analyze_bytes(raw_jpeg, "fallback.jpg")
    assert res_fb["status"] == AlignmentStatus.POSSIBLE_MISALIGNMENT
    assert res_fb["image_quality"] == "low_landmark_confidence"

    # 5. Invalid image bytes
    with pytest.raises(ValueError, match="Unable to decode"):
        analyzer_pos.analyze_bytes(b"not-an-image", "bad.jpg")


@pytest.mark.asyncio
async def test_analyze_screening_route_paths(
    authenticated_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "screening_upload_enabled", False)
    resp_403 = await authenticated_client.post(
        "/api/v1/images/screening/analyze",
        files={"image": ("eye.jpg", b"fake-jpeg-bytes", "image/jpeg")},
    )
    assert resp_403.status_code == 403

    monkeypatch.setattr(settings, "screening_upload_enabled", True)
    resp_400 = await authenticated_client.post(
        "/api/v1/images/screening/analyze",
        files={"image": ("empty.jpg", b"", "image/jpeg")},
    )
    assert resp_400.status_code == 400

    mock_analyzer = MagicMock()
    mock_analyzer.analyze_bytes.side_effect = ValueError("Unable to decode uploaded image bytes.")
    with patch("app.api.routes.images.get_analyzer", return_value=mock_analyzer):
        resp_422 = await authenticated_client.post(
            "/api/v1/images/screening/analyze",
            files={"image": ("bad.jpg", b"corrupt", "image/jpeg")},
        )
    assert resp_422.status_code == 422

    mock_analyzer.analyze_bytes.side_effect = None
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
        resp_201 = await authenticated_client.post(
            "/api/v1/images/screening/analyze",
            files={"image": ("eye.jpg", b"\xff\xd8\xff\xe0test", "image/jpeg")},
        )
    assert resp_201.status_code == 201
    body = resp_201.json()
    assert body["status"] == "possible_misalignment"
    assert body["deviation_type"] == "horizontal"
    assert body["requires_professional_review"] is True