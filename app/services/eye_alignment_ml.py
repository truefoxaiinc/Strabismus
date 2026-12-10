from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import cv2
import joblib
import mediapipe as mp
import numpy as np
import open_clip
import torch
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision
from PIL import Image

from app.models.result import AlignmentStatus, DeviationType

logger = logging.getLogger(__name__)

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except ImportError:
    logger.debug("pillow-heif not installed; HEIC decoding disabled.")

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_TASK_PATH = Path(os.getenv("FACE_LANDMARKER_PATH", BASE_DIR / "weights" / "face_landmarker.task"))
DEFAULT_MODEL_PATH = Path(
    os.getenv("STRABISMUS_ENSEMBLE_PATH", BASE_DIR / "weights" / "strabismus_biomedclip_ensemble.joblib")
)

IMG_LEFT_EYE_IDXS = [33, 133, 159, 145, 153, 154, 155, 157, 158, 160, 161, 163, 173]
IMG_RIGHT_EYE_IDXS = [362, 263, 386, 374, 380, 381, 382, 384, 385, 387, 388, 390, 398]
IMG_LEFT_OUTER_IDX = 33
IMG_LEFT_INNER_IDX = 133
IMG_RIGHT_INNER_IDX = 362
IMG_RIGHT_OUTER_IDX = 263

DEFAULT_BINARY_THRESHOLD = 0.40
CLINICAL_GUARDRAIL_HORIZ_ASYM = 0.130
CLINICAL_GUARDRAIL_VERT_ASYM = 0.140
ALGORITHM_VERSION = "biomedclip-mediapipe-v1.0"


def _detect_pupil_and_clr(
    eye_bgr: np.ndarray | None,
) -> tuple[tuple[float, float] | None, tuple[float, float] | None]:
    if eye_bgr is None or eye_bgr.size == 0:
        return None, None
    gray = cv2.cvtColor(eye_bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    cx0, cy0 = w // 2, h // 2
    rx, ry = max(4, int(w * 0.35)), max(4, int(h * 0.38))
    x1, x2 = max(0, cx0 - rx), min(w, cx0 + rx)
    y1, y2 = max(0, cy0 - ry), min(h, cy0 + ry)
    sub = gray[y1:y2, x1:x2]
    if sub.size == 0:
        return (float(cx0), float(cy0)), (float(cx0), float(cy0))

    blur = cv2.GaussianBlur(sub, (5, 5), 0)
    p_thr = np.percentile(blur, 18)
    p_mask = (blur <= p_thr).astype(np.uint8)
    m_p = cv2.moments(p_mask)
    if m_p["m00"] > 0:
        px = x1 + m_p["m10"] / m_p["m00"]
        py = y1 + m_p["m01"] / m_p["m00"]
    else:
        px, py = float(cx0), float(cy0)

    sr = max(4, int(min(w, h) * 0.25))
    sx1, sx2 = max(0, int(round(px)) - sr), min(w, int(round(px)) + sr)
    sy1, sy2 = max(0, int(round(py)) - sr), min(h, int(round(py)) + sr)
    c_sub = blur[sy1:sy2, sx1:sx2]
    if c_sub.size > 0 and float(c_sub.max()) >= 170.0:
        c_thr = max(170.0, float(np.percentile(c_sub, 92)))
        c_mask = (c_sub >= c_thr).astype(np.uint8)
        m_c = cv2.moments(c_mask)
        if m_c["m00"] > 0:
            cx = sx1 + m_c["m10"] / m_c["m00"]
            cy = sy1 + m_c["m01"] / m_c["m00"]
        else:
            cx, cy = px, py
    else:
        cx, cy = px, py

    return (px, py), (cx, cy)


class EyeAlignmentAnalyzer:
    def __init__(self, task_path: Path = DEFAULT_TASK_PATH, model_path: Path = DEFAULT_MODEL_PATH) -> None:
        if not task_path.exists():
            raise FileNotFoundError(f"MediaPipe FaceLandmarker model not found: {task_path}")
        if not model_path.exists():
            raise FileNotFoundError(f"Strabismus ensemble bundle not found: {model_path}")

        base_options = mp_python.BaseOptions(model_asset_path=str(task_path))
        options = mp_vision.FaceLandmarkerOptions(
            base_options=base_options,
            running_mode=mp_vision.RunningMode.IMAGE,
            num_faces=1,
            min_face_detection_confidence=0.25,
            min_face_presence_confidence=0.25,
        )
        self.landmarker = mp_vision.FaceLandmarker.create_from_options(options)

        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        model_id = "hf-hub:microsoft/BiomedCLIP-PubMedBERT_256-vit_base_patch16_224"
        model, _, preprocess = open_clip.create_model_and_transforms(model_id)
        self.clip_model = model.to(self.device).eval()
        self.clip_preprocess = preprocess
        self.artifact: dict[str, Any] = joblib.load(model_path)

    def _encode_bgr(self, img_bgr: np.ndarray) -> np.ndarray:
        rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        tensor = self.clip_preprocess(Image.fromarray(rgb)).unsqueeze(0).to(self.device)
        with torch.no_grad():
            feat = self.clip_model.encode_image(tensor)
            feat = feat / feat.norm(dim=-1, keepdim=True)
        return feat.squeeze(0).cpu().numpy().astype(np.float32)

    def analyze_bytes(self, image_bytes: bytes, filename: str = "screening.jpg") -> dict[str, Any]:
        arr = np.frombuffer(image_bytes, np.uint8)
        img_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img_bgr is None:
            raise ValueError("Unable to decode uploaded image bytes.")

        h, w = img_bgr.shape[:2]
        l_crop, r_crop = None, None
        geom = {
            "iris_horiz_asym": 0.0,
            "iris_vert_asym": 0.0,
            "l_med": 0.5,
            "r_med": 0.5,
            "l_vert": 0.5,
            "r_vert": 0.5,
            "med_sum_dev": 0.0,
            "max_med_offset": 0.0,
            "vert_sum_dev": 0.0,
            "head_roll_deg": 0.0,
            "eye_aspect_asym": 0.0,
            "dx_norm": 0.0,
            "dy_norm": 0.0,
            "max_clr_diff": 0.0,
            "clr_sym_diff": 0.0,
            "is_fallback": 1,
        }
        locator_used = "Fallback"
        subtype: str | None = "none"
        affected_eye: str | None = None

        rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        res = self.landmarker.detect(mp_img)
        if res.face_landmarks:
            lms = res.face_landmarks[0]
            locator_used = "MediaPipe FaceLandmarker"
            geom["is_fallback"] = 0

            def crop_eye(idxs: list[int]) -> np.ndarray | None:
                xs = [int(round(lms[i].x * w)) for i in idxs if i < len(lms)]
                ys = [int(round(lms[i].y * h)) for i in idxs if i < len(lms)]
                if len(xs) < 2 or len(ys) < 2:
                    return None
                ew = max(12, max(xs) - min(xs))
                eh = max(8, max(ys) - min(ys))
                pad_x = int(round(ew * 0.22))
                pad_y = int(round(eh * 0.45))
                x1, y1 = max(0, min(xs) - pad_x), max(0, min(ys) - pad_y)
                x2, y2 = min(w, max(xs) + pad_x), min(h, max(ys) + pad_y)
                patch = img_bgr[y1:y2, x1:x2]
                return patch if patch.size > 0 else None

            l_crop = crop_eye(IMG_LEFT_EYE_IDXS)
            r_crop = crop_eye(IMG_RIGHT_EYE_IDXS)

            if len(lms) >= 478:
                l_ix, l_iy = lms[468].x * w, lms[468].y * h
                r_ix, r_iy = lms[473].x * w, lms[473].y * h
                l_ox, l_oy = lms[IMG_LEFT_OUTER_IDX].x * w, lms[IMG_LEFT_OUTER_IDX].y * h
                l_inx = lms[IMG_LEFT_INNER_IDX].x * w
                r_inx = lms[IMG_RIGHT_INNER_IDX].x * w
                r_ox, r_oy = lms[IMG_RIGHT_OUTER_IDX].x * w, lms[IMG_RIGHT_OUTER_IDX].y * h
                l_ty, l_by = lms[159].y * h, lms[145].y * h
                r_ty, r_by = lms[386].y * h, lms[374].y * h

                l_span = max(6.0, abs(l_inx - l_ox))
                r_span = max(6.0, abs(r_ox - r_inx))
                l_med = float(np.clip((l_inx - l_ix) / l_span, 0.0, 1.0))
                r_med = float(np.clip((r_ix - r_inx) / r_span, 0.0, 1.0))

                l_vspan = max(4.0, abs(l_by - l_ty))
                r_vspan = max(4.0, abs(r_by - r_ty))
                l_vert = float(np.clip((l_iy - l_ty) / l_vspan, 0.0, 1.0))
                r_vert = float(np.clip((r_iy - r_ty) / r_vspan, 0.0, 1.0))

                roll_rad = np.arctan2(r_oy - l_oy, max(10.0, r_ox - l_ox))
                geom["l_med"] = round(l_med, 4)
                geom["r_med"] = round(r_med, 4)
                geom["l_vert"] = round(l_vert, 4)
                geom["r_vert"] = round(r_vert, 4)
                geom["iris_horiz_asym"] = round(abs(l_med - r_med), 4)
                geom["iris_vert_asym"] = round(abs(l_vert - r_vert), 4)
                geom["med_sum_dev"] = round(abs((l_med + r_med) - 1.0), 4)
                geom["max_med_offset"] = round(max(abs(l_med - 0.5), abs(r_med - 0.5)), 4)
                geom["vert_sum_dev"] = round(abs((l_vert + r_vert) - 1.0), 4)
                geom["head_roll_deg"] = round(abs(float(np.degrees(roll_rad))), 4)
                geom["eye_aspect_asym"] = round(abs((l_vspan / l_span) - (r_vspan / r_span)), 4)

                nasal_r, nasal_l = max(0.0, 0.48 - l_med), max(0.0, 0.48 - r_med)
                temp_r, temp_l = max(0.0, l_med - 0.52), max(0.0, r_med - 0.52)
                if max(temp_r, temp_l) > max(nasal_r, nasal_l):
                    subtype = "exotropia"
                    affected_eye = "right" if temp_r >= temp_l else "left"
                else:
                    subtype = "esotropia"
                    affected_eye = "right" if nasal_r >= nasal_l else "left"

        if l_crop is None or r_crop is None:
            resized = cv2.resize(img_bgr, (512, 512))
            l_crop = resized[180:235, 110:215]
            r_crop = resized[180:235, 297:402]

        half_w, target_h = 112, 112
        l_res = cv2.resize(l_crop, (half_w, target_h), interpolation=cv2.INTER_AREA)
        r_res = cv2.resize(r_crop, (half_w, target_h), interpolation=cv2.INTER_AREA)

        lp, lc = _detect_pupil_and_clr(l_res)
        rp, rc = _detect_pupil_and_clr(r_res)
        if lp and lc and rp and rc:
            ldx, ldy = lp[0] - lc[0], lp[1] - lc[1]
            rdx, rdy = rp[0] - rc[0], rp[1] - rc[1]
            geom["dx_norm"] = round(abs(abs(ldx) - abs(rdx)) / float(half_w), 4)
            geom["dy_norm"] = round(abs(abs(ldy) - abs(rdy)) / float(target_h), 4)
            geom["max_clr_diff"] = round(max(abs(ldx), abs(rdx)) / float(half_w), 4)
            geom["clr_sym_diff"] = round(abs(ldx + rdx) / float(half_w), 4)

        emb_pair = self._encode_bgr(np.hstack([l_res, r_res]))
        emb_face = self._encode_bgr(img_bgr)

        geo_vec = np.array(
            [
                geom["iris_horiz_asym"],
                geom["iris_vert_asym"],
                geom["med_sum_dev"],
                geom["max_med_offset"],
                geom["vert_sum_dev"],
                geom["head_roll_deg"],
                geom["eye_aspect_asym"],
                abs(geom["l_med"] - 0.5),
                abs(geom["r_med"] - 0.5),
                abs(geom["l_vert"] - 0.5),
                abs(geom["r_vert"] - 0.5),
                geom["dx_norm"],
                geom["dy_norm"],
                geom["max_clr_diff"],
                geom["clr_sym_diff"],
                float(geom["is_fallback"]),
            ],
            dtype=np.float32,
        )

        bin_thr = max(
            DEFAULT_BINARY_THRESHOLD, float(self.artifact.get("binary_threshold", DEFAULT_BINARY_THRESHOLD))
        )
        horiz_guard = max(
            CLINICAL_GUARDRAIL_HORIZ_ASYM,
            float(self.artifact.get("clinical_guardrail_horiz_asym", CLINICAL_GUARDRAIL_HORIZ_ASYM)),
        )
        vert_guard = float(self.artifact.get("clinical_guardrail_vert_asym", CLINICAL_GUARDRAIL_VERT_ASYM))

        probs = []
        for fb in self.artifact["fold_bundles"]:
            xf = np.column_stack(
                [
                    [0.6 * fb["pair_pipe"].predict_proba(emb_pair.reshape(1, -1))[0, 1]],
                    [0.6 * fb["face_pipe"].predict_proba(emb_face.reshape(1, -1))[0, 1]],
                    1.5 * fb["geo_sc"].transform(geo_vec.reshape(1, -1)),
                ]
            )
            pv = (
                0.35 * fb["et"].predict_proba(xf)[0, 1]
                + 0.30 * fb["rf"].predict_proba(xf)[0, 1]
                + 0.20 * fb["gb"].predict_proba(xf)[0, 1]
                + 0.15 * fb["lr"].predict_proba(xf)[0, 1]
            )
            probs.append(float(pv))

        ens_prob = round(float(np.mean(probs)), 4)
        guard_hit = geom["is_fallback"] == 0 and (
            geom["iris_horiz_asym"] >= horiz_guard or geom["iris_vert_asym"] >= vert_guard
        )
        is_pos = bool(guard_hit or ens_prob >= bin_thr)

        if is_pos:
            status_val = AlignmentStatus.POSSIBLE_MISALIGNMENT
            dev_type = (
                DeviationType.VERTICAL
                if geom["iris_vert_asym"] >= vert_guard
                else DeviationType.HORIZONTAL
            )
            confidence_score = round(min(1.0, max(ens_prob, 0.75 if guard_hit else ens_prob)), 4)
            observation = "possible eye misalignment observed"
        else:
            status_val = AlignmentStatus.ORTHOTROPIC
            dev_type = DeviationType.NONE
            subtype = None
            affected_eye = None
            confidence_score = round(min(1.0, max(0.0, 1.0 - ens_prob)), 4)
            observation = "no eye misalignment observed"

        image_quality = "acceptable" if geom["is_fallback"] == 0 else "low_landmark_confidence"

        return {
            "status": status_val,
            "deviation_type": dev_type,
            "subtype": subtype,
            "affected_eye": affected_eye,
            "dx": geom["iris_horiz_asym"],
            "dy": geom["iris_vert_asym"],
            "confidence": confidence_score,
            "image_quality": image_quality,
            "requires_professional_review": is_pos,
            "algorithm_version": ALGORITHM_VERSION,
            "details": {
                "filename": filename,
                "eye_locator": locator_used,
                "prediction": "POSITIVE" if is_pos else "NEGATIVE",
                "is_positive": is_pos,
                "needs_review": False,
                "ensemble_prob": ens_prob,
                "binary_threshold": round(bin_thr, 4),
                "horiz_guardrail": round(horiz_guard, 4),
                "observation": observation,
                "metrics": geom,
            },
        }


@lru_cache(maxsize=1)
def get_analyzer() -> EyeAlignmentAnalyzer:
    return EyeAlignmentAnalyzer()