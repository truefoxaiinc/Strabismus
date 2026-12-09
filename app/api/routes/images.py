from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.models.image import ImageAsset, ImagePurpose
from app.schemas.image import ImageRead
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
