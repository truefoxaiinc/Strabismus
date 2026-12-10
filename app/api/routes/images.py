from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.models.image import ImageAsset, ImagePurpose
from app.models.result import ScreeningResult
from app.schemas.image import ImageRead
from app.schemas.result import ResultRead
from app.services.eye_alignment_ml import get_analyzer
from app.services.storage import storage

router = APIRouter(prefix="/images", tags=["Images"])


@router.post("/screening", response_model=ImageRead, status_code=status.HTTP_201_CREATED)
async def upload_screening_image(
    current_user: CurrentUser,
    db: DbSession,
    image: UploadFile = File(...),
) -> ImageAsset:
    if not settings.screening_upload_enabled:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Screening image upload is disabled; analysis is configured to run on-device",
        )
    stored = await storage.save_image(current_user.id, ImagePurpose.SCREENING, image)
    asset = ImageAsset(
        user_id=current_user.id,
        purpose=ImagePurpose.SCREENING,
        storage_key=stored.key,
        content_type=stored.content_type,
        byte_size=stored.byte_size,
        sha256=stored.sha256,
        expires_at=datetime.now(UTC) + timedelta(minutes=settings.screening_image_ttl_minutes),
    )
    db.add(asset)
    await db.commit()
    await db.refresh(asset)
    return asset


@router.post("/screening/analyze", response_model=ResultRead, status_code=status.HTTP_201_CREATED)
async def analyze_screening_image(
    current_user: CurrentUser,
    db: DbSession,
    image: UploadFile = File(...),
) -> ScreeningResult:
    if not settings.screening_upload_enabled:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Screening image upload is disabled; analysis is configured to run on-device",
        )
    raw_bytes = await image.read()
    if not raw_bytes:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Uploaded image file is empty")
    try:
        analysis = await run_in_threadpool(
            get_analyzer().analyze_bytes,
            raw_bytes,
            image.filename or "screening.jpg",
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc

    result = ScreeningResult(user_id=current_user.id, **analysis)
    db.add(result)
    await db.commit()
    await db.refresh(result)
    return result