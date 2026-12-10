from __future__ import annotations

import argparse
import glob
import json
import logging
import os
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
from sklearn.decomposition import PCA
from sklearn.ensemble import (
    ExtraTreesClassifier,
    GradientBoostingClassifier,
    RandomForestClassifier,
)
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

logger = logging.getLogger(__name__)

IMG_LEFT_EYE_IDXS = [33, 133, 159, 145, 153, 154, 155, 157, 158, 160, 161, 163, 173]
IMG_RIGHT_EYE_IDXS = [362, 263, 386, 374, 380, 381, 382, 384, 385, 387, 388, 390, 398]
IMG_LEFT_OUTER_IDX = 33
IMG_LEFT_INNER_IDX = 133
IMG_RIGHT_INNER_IDX = 362
IMG_RIGHT_OUTER_IDX = 263

DEFAULT_BINARY_THRESHOLD = 0.40
CLINICAL_GUARDRAIL_HORIZ_ASYM = 0.130
CLINICAL_GUARDRAIL_VERT_ASYM = 0.140


def _parse_label_cell(val: Any) -> int | None:
    import pandas as pd

    if pd.isna(val):
        return None
    s = str(val).strip().upper()
    pos_tokens = (
        "Y",
        "YES",
        "1",
        "TRUE",
        "POSITIVE",
        "STRABISMUS",
        "ESOTROPIA",
        "EXOTROPIA",
        "HYPERTROPIA",
        "HYPOTROPIA",
    )
    neg_tokens = ("N", "NO", "0", "FALSE", "NEGATIVE", "NORMAL", "ORTHOTROPIC", "CONTROL", "NONE")
    if s in pos_tokens:
        return 1
    if s in neg_tokens:
        return 0
    return None


def _find_excel_file(patterns: list[str]) -> str | None:
    for pat in patterns:
        if os.path.exists(pat):
            return pat
        matches = sorted(glob.glob(pat))
        if matches:
            return matches[0]
    return None


def _extract_labels_from_sheet(df: Any, offset_mode: str = "oct2022") -> dict[int, int]:
    import pandas as pd

    strab_cols = [c for c in df.columns if "strab" in str(c).lower()]
    if not strab_cols:
        for r_i in range(min(5, len(df))):
            row_vals = [str(v).strip() for v in df.iloc[r_i].tolist()]
            if any("strab" in rv.lower() for rv in row_vals):
                df = df.iloc[r_i + 1 :].copy()
                df.columns = [
                    rv if rv and rv.lower() != "nan" else f"col_{j}"
                    for j, rv in enumerate(row_vals)
                ]
                strab_cols = [c for c in df.columns if "strab" in str(c).lower()]
                break

    if not strab_cols:
        for c in df.columns:
            if sum(_parse_label_cell(v) is not None for v in df[c]) >= 15:
                strab_cols = [c]
                break

    mapping: dict[int, int] = {}
    if not strab_cols:
        return mapping

    sc = strab_cols[0]
    id_names = ("no.", "no", "id", "image", "photo", "file", "filename")
    no_cols = [c for c in df.columns if str(c).strip().lower() in id_names]
    nc = no_cols[0] if no_cols else None

    seq = 0
    for _, r in df.iterrows():
        lbl = _parse_label_cell(r.get(sc))
        if lbl is None:
            continue
        assigned_no = None
        if nc is not None and pd.notna(r.get(nc)):
            raw_str = str(r.get(nc)).strip().replace(".0", "")
            digits = "".join(ch for ch in os.path.splitext(raw_str)[0] if ch.isdigit())
            if digits:
                num_val = int(digits)
                assigned_no = (25 + num_val) if offset_mode == "oct2022" else (
                    (72 + num_val) if num_val <= 30 else num_val
                )
        if assigned_no is None:
            assigned_no = (26 + seq) if offset_mode == "oct2022" else (73 + seq)
        mapping[assigned_no] = lbl
        seq += 1

    return mapping


def load_ground_truth_map(data_dir: str = "data") -> dict[int, int]:
    import pandas as pd

    pos_1_25 = {1, 2, 3, 4, 9, 10, 11, 12, 13, 14, 16, 17, 18, 19, 20, 21, 22}
    gt_map = {n: (1 if n in pos_1_25 else 0) for n in range(1, 26)}

    oct_path = _find_excel_file([
        os.path.join(data_dir, "Waterloo Data to send Oct 2022.xlsx"),
        "Waterloo Data to send Oct 2022.xlsx",
        os.path.join(data_dir, "*Waterloo*Oct*2022*.xlsx"),
    ])
    if oct_path and os.path.exists(oct_path):
        xls_oct = pd.ExcelFile(oct_path)
        for sh in xls_oct.sheet_names:
            df_sh = pd.read_excel(oct_path, sheet_name=sh)
            gt_map.update(_extract_labels_from_sheet(df_sh, offset_mode="oct2022"))

    w11_path = _find_excel_file([
        os.path.join(data_dir, "_Waterloo Photos .xlsx"),
        os.path.join(data_dir, "_Waterloo Photos 11.xlsx"),
        "_Waterloo Photos .xlsx",
        os.path.join(data_dir, "*Waterloo Photos*.xlsx"),
    ])
    if w11_path and os.path.exists(w11_path):
        xls_w11 = pd.ExcelFile(w11_path)
        for sh in xls_w11.sheet_names:
            df_sh = pd.read_excel(w11_path, sheet_name=sh)
            gt_map.update(_extract_labels_from_sheet(df_sh, offset_mode="w11"))

    return gt_map


def build_landmarker(task_model_path: str = "weights/face_landmarker.task") -> Any:
    if not os.path.exists(task_model_path):
        raise RuntimeError(f"MediaPipe FaceLandmarker model not found at '{task_model_path}'.")
    base_options = mp_python.BaseOptions(model_asset_path=task_model_path)
    options = mp_vision.FaceLandmarkerOptions(
        base_options=base_options,
        running_mode=mp_vision.RunningMode.IMAGE,
        num_faces=1,
        min_face_detection_confidence=0.25,
        min_face_presence_confidence=0.25,
    )
    return mp_vision.FaceLandmarker.create_from_options(options)


def build_biomedclip_encoder() -> tuple[Any, Any, str]:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model_id = "hf-hub:microsoft/BiomedCLIP-PubMedBERT_256-vit_base_patch16_224"
    model, _, preprocess = open_clip.create_model_and_transforms(model_id)
    model = model.to(device).eval()
    return model, preprocess, device


def encode_image_bgr(encoder_bundle: tuple[Any, Any, str], img_bgr: np.ndarray) -> np.ndarray:
    model, preprocess, device = encoder_bundle
    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    tensor = preprocess(Image.fromarray(rgb)).unsqueeze(0).to(device)
    with torch.no_grad():
        feat = model.encode_image(tensor)
        feat = feat / feat.norm(dim=-1, keepdim=True)
    return feat.squeeze(0).cpu().numpy().astype(np.float32)


def detect_pupil_and_clr(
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


def extract_full_features(
    img_bgr: np.ndarray,
    landmarker: Any,
    encoder_bundle: tuple[Any, Any, str],
    out_size: tuple[int, int] = (224, 112),
) -> tuple[dict[str, Any], np.ndarray, np.ndarray, np.ndarray, str, dict[str, Any]]:
    h, w = img_bgr.shape[:2]
    l_crop, r_crop = None, None
    annotated = img_bgr.copy()

    geom: dict[str, Any] = {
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
    subtype = "NONE"
    dominant_eye = "None"

    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    res = landmarker.detect(mp_img)
    if res.face_landmarks:
        lms = res.face_landmarks[0]
        locator_used = "MediaPipe FaceLandmarker"
        geom["is_fallback"] = 0

        def crop_eye(idxs: list[int]) -> tuple[np.ndarray | None, tuple[int, int, int, int] | None]:
            xs = [int(round(lms[i].x * w)) for i in idxs if i < len(lms)]
            ys = [int(round(lms[i].y * h)) for i in idxs if i < len(lms)]
            if len(xs) < 2 or len(ys) < 2:
                return None, None
            ew = max(12, max(xs) - min(xs))
            eh = max(8, max(ys) - min(ys))
            pad_x = int(round(ew * 0.22))
            pad_y = int(round(eh * 0.45))
            x1, y1 = max(0, min(xs) - pad_x), max(0, min(ys) - pad_y)
            x2, y2 = min(w, max(xs) + pad_x), min(h, max(ys) + pad_y)
            patch = img_bgr[y1:y2, x1:x2]
            return (patch if patch.size > 0 else None), (x1, y1, x2, y2)

        l_crop, l_box = crop_eye(IMG_LEFT_EYE_IDXS)
        r_crop, r_box = crop_eye(IMG_RIGHT_EYE_IDXS)

        if l_box is not None:
            cv2.rectangle(annotated, (l_box[0], l_box[1]), (l_box[2], l_box[3]), (0, 180, 255), 2)
        if r_box is not None:
            cv2.rectangle(annotated, (r_box[0], r_box[1]), (r_box[2], r_box[3]), (0, 180, 255), 2)

        if len(lms) >= 478:
            l_ix, l_iy = lms[468].x * w, lms[468].y * h
            r_ix, r_iy = lms[473].x * w, lms[473].y * h
            l_ox, l_oy = lms[IMG_LEFT_OUTER_IDX].x * w, lms[IMG_LEFT_OUTER_IDX].y * h
            l_inx = lms[IMG_LEFT_INNER_IDX].x * w
            r_inx = lms[IMG_RIGHT_INNER_IDX].x * w
            r_ox, r_oy = lms[IMG_RIGHT_OUTER_IDX].x * w, lms[IMG_RIGHT_OUTER_IDX].y * h
            l_ty, l_by = lms[159].y * h, lms[145].y * h
            r_ty, r_by = lms[386].y * h, lms[374].y * h

            cv2.circle(annotated, (int(round(l_ix)), int(round(l_iy))), 3, (0, 0, 255), -1)
            cv2.circle(annotated, (int(round(r_ix)), int(round(r_iy))), 3, (255, 0, 255), -1)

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
                subtype = "EXOTROPIA"
                dominant_eye = "Participant's Right Eye" if temp_R_gt(temp_r, temp_l) else "Participant's Left Eye"
            else:
                subtype = "ESOTROPIA"
                dominant_eye = "Participant's Right Eye" if nasal_r >= nasal_l else "Participant's Left Eye"

    if l_crop is None or r_crop is None:
        resized = cv2.resize(img_bgr, (512, 512))
        l_crop = resized[180:235, 110:215]
        r_crop = resized[180:235, 297:402]

    half_w, target_h = out_size[0] // 2, out_size[1]
    l_res = cv2.resize(l_crop, (half_w, target_h), interpolation=cv2.INTER_AREA)
    r_res = cv2.resize(r_crop, (half_w, target_h), interpolation=cv2.INTER_AREA)

    lp, lc = detect_pupil_and_clr(l_res)
    rp, rc = detect_pupil_and_clr(r_res)
    if lp and lc and rp and rc:
        ldx, ldy = lp[0] - lc[0], lp[1] - lc[1]
        rdx, rdy = rp[0] - rc[0], rp[1] - rc[1]
        geom["dx_norm"] = round(abs(abs(ldx) - abs(rdx)) / float(half_w), 4)
        geom["dy_norm"] = round(abs(abs(ldy) - abs(rdy)) / float(target_h), 4)
        geom["max_clr_diff"] = round(max(abs(ldx), abs(rdx)) / float(half_w), 4)
        geom["clr_sym_diff"] = round(abs(ldx + rdx) / float(half_w), 4)

    emb_pair = encode_image_bgr(encoder_bundle, np.hstack([l_res, r_res]))
    emb_face = encode_image_bgr(encoder_bundle, img_bgr)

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

    meta = {"subtype": subtype, "dominant_eye": dominant_eye, "annotated_image": annotated}
    return geom, geo_vec, emb_pair, emb_face, locator_used, meta


def temp_R_gt(temp_r: float, temp_l: float) -> bool:
    return temp_r >= temp_l


def find_optimal_binary_threshold(
    y_true: np.ndarray,
    probs: np.ndarray,
    horiz_asym: np.ndarray,
    vert_asym: np.ndarray,
    is_fallback: np.ndarray,
    h_guard: float,
    v_guard: float,
) -> float:
    pos_mask = y_true == 1
    best_thr = DEFAULT_BINARY_THRESHOLD
    best_acc = -1.0
    for thr in np.linspace(DEFAULT_BINARY_THRESHOLD, 0.60, 41):
        guard_hit = (is_fallback == 0) & ((horiz_asym >= h_guard) | (vert_asym >= v_guard))
        preds = np.where(guard_hit | (probs >= thr), 1, 0)
        if np.any(pos_mask) and np.any(preds[pos_mask] == 0):
            continue
        acc = float(np.mean(preds == y_true))
        if acc > best_acc:
            best_acc = acc
            best_thr = float(thr)
    return best_thr


def train_and_save_bundle(
    image_dir: str = "images",
    data_dir: str = "data",
    task_path: str = "weights/face_landmarker.task",
    model_out: str = "weights/strabismus_biomedclip_ensemble.joblib",
) -> None:
    gt_map = load_ground_truth_map(data_dir=data_dir)
    landmarker = build_landmarker(task_path)
    encoder_bundle = build_biomedclip_encoder()

    records: list[dict[str, Any]] = []
    try:
        for fn in sorted(os.listdir(image_dir)):
            if not fn.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".webp")):
                continue
            stem = os.path.splitext(fn)[0]
            gt_label = gt_map.get(int(stem), None) if stem.isdigit() else None
            if gt_label is None:
                continue
            img = cv2.imread(os.path.join(image_dir, fn))
            if img is None:
                continue
            geom, geo_vec, emb_pair, emb_face, loc, _ = extract_full_features(
                img, landmarker, encoder_bundle
            )
            records.append({
                "filename": fn,
                "gt_label": int(gt_label),
                "geom": geom,
                "geo_vec": geo_vec,
                "emb_pair": emb_pair,
                "emb_face": emb_face,
                "locator": loc,
            })
    finally:
        landmarker.close()

    if len(records) < 10:
        raise RuntimeError(f"Insufficient labeled images in '{image_dir}' (found {len(records)}).")

    X_geo = np.vstack([r["geo_vec"] for r in records])
    X_pair = np.vstack([r["emb_pair"] for r in records])
    X_face = np.vstack([r["emb_face"] for r in records])
    y_all = np.array([r["gt_label"] for r in records], dtype=int)
    h_all = np.array([r["geom"]["iris_horiz_asym"] for r in records], dtype=float)
    v_all = np.array([r["geom"]["iris_vert_asym"] for r in records], dtype=float)
    fb_all = np.array([r["geom"]["is_fallback"] for r in records], dtype=int)

    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    fold_bundles: list[dict[str, Any]] = []
    thrs: list[float] = []
    oof_preds = np.zeros(len(records), dtype=int)

    for tr_i, va_i in skf.split(np.arange(len(records)), y_all):
        y_tr = y_all[tr_i]
        n_comp = min(20, len(tr_i) - 3)

        pair_pipe = Pipeline([
            ("sc", StandardScaler()),
            ("pca", PCA(n_components=n_comp, random_state=42)),
            ("lr", LogisticRegression(C=0.4, class_weight="balanced", max_iter=1000, random_state=42)),
        ])
        face_pipe = Pipeline([
            ("sc", StandardScaler()),
            ("pca", PCA(n_components=n_comp, random_state=42)),
            ("lr", LogisticRegression(C=0.4, class_weight="balanced", max_iter=1000, random_state=42)),
        ])
        pair_pipe.fit(X_pair[tr_i], y_tr)
        face_pipe.fit(X_face[tr_i], y_tr)

        geo_sc = StandardScaler()
        Xg_tr = geo_sc.fit_transform(X_geo[tr_i])
        Xg_va = geo_sc.transform(X_geo[va_i])

        X_tr_fuse = np.column_stack([
            pair_pipe.predict_proba(X_pair[tr_i])[:, 1],
            face_pipe.predict_proba(X_face[tr_i])[:, 1],
            Xg_tr,
        ])
        X_va_fuse = np.column_stack([
            pair_pipe.predict_proba(X_pair[va_i])[:, 1],
            face_pipe.predict_proba(X_face[va_i])[:, 1],
            Xg_va,
        ])

        et = ExtraTreesClassifier(n_estimators=300, max_depth=5, class_weight="balanced", random_state=42)
        rf = RandomForestClassifier(n_estimators=300, max_depth=5, class_weight="balanced", random_state=42)
        gb = GradientBoostingClassifier(n_estimators=120, max_depth=3, learning_rate=0.05, random_state=42)
        lr = LogisticRegression(C=0.5, class_weight="balanced", max_iter=1000, random_state=42)

        for clf in (et, rf, gb, lr):
            clf.fit(X_tr_fuse, y_tr)

        tr_p = (
            0.35 * et.predict_proba(X_tr_fuse)[:, 1]
            + 0.30 * rf.predict_proba(X_tr_fuse)[:, 1]
            + 0.20 * gb.predict_proba(X_tr_fuse)[:, 1]
            + 0.15 * lr.predict_proba(X_tr_fuse)[:, 1]
        )
        va_p = (
            0.35 * et.predict_proba(X_va_fuse)[:, 1]
            + 0.30 * rf.predict_proba(X_va_fuse)[:, 1]
            + 0.20 * gb.predict_proba(X_va_fuse)[:, 1]
            + 0.15 * lr.predict_proba(X_va_fuse)[:, 1]
        )

        thr = find_optimal_binary_threshold(
            y_tr,
            tr_p,
            h_all[tr_i],
            v_all[tr_i],
            fb_all[tr_i],
            CLINICAL_GUARDRAIL_HORIZ_ASYM,
            CLINICAL_GUARDRAIL_VERT_ASYM,
        )
        thrs.append(thr)
        fold_bundles.append({
            "pair_pipe": pair_pipe,
            "face_pipe": face_pipe,
            "geo_sc": geo_sc,
            "et": et,
            "rf": rf,
            "gb": gb,
            "lr": lr,
        })

        for idx_r, prob in zip(va_i, va_p, strict=True):
            guard_hit = (fb_all[idx_r] == 0) and (
                (h_all[idx_r] >= CLINICAL_GUARDRAIL_HORIZ_ASYM)
                or (v_all[idx_r] >= CLINICAL_GUARDRAIL_VERT_ASYM)
            )
            oof_preds[idx_r] = 1 if (guard_hit or prob >= thr) else 0

    mean_thr = max(DEFAULT_BINARY_THRESHOLD, float(np.mean(thrs)))
    tn, fp, fn, tp = confusion_matrix(y_all, oof_preds, labels=[0, 1]).ravel()
    oof_acc_pct = round((tp + tn) / len(y_all) * 100.0, 2)
    oof_tpr = round(tp / (tp + fn), 4) if (tp + fn) > 0 else 0.0
    oof_tnr = round(tn / (tn + fp), 4) if (tn + fp) > 0 else 0.0

    artifact = {
        "fold_bundles": fold_bundles,
        "binary_threshold": mean_thr,
        "clinical_guardrail_horiz_asym": CLINICAL_GUARDRAIL_HORIZ_ASYM,
        "clinical_guardrail_vert_asym": CLINICAL_GUARDRAIL_VERT_ASYM,
        "binary_only": True,
        "n_train_images": len(records),
        "cv_binary_accuracy_pct": oof_acc_pct,
        "cv_sensitivity_tpr": oof_tpr,
        "cv_specificity_tnr": oof_tnr,
    }
    Path(model_out).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, model_out)
    logger.info(
        "Saved binary ensemble bundle (%d images, Thr: %.3f, Acc: %.2f%%, TPR: %.4f) -> %s",
        len(records),
        mean_thr,
        oof_acc_pct,
        oof_tpr,
        model_out,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="BiomedCLIP + MediaPipe Strabismus Training Script")
    parser.add_argument("--train", action="store_true", help="Train 5-fold binary ensemble bundle")
    parser.add_argument("--images", type=str, default="images", help="Directory with training images")
    parser.add_argument("--data-dir", type=str, default="data", help="Directory with ground-truth sheets")
    parser.add_argument(
        "--model",
        type=str,
        default="weights/strabismus_biomedclip_ensemble.joblib",
        help="Output .joblib bundle path",
    )
    args = parser.parse_args()
    if args.train:
        train_and_save_bundle(image_dir=args.images, data_dir=args.data_dir, model_out=args.model)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()