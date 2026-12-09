from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.models.image import ImageAsset, ImagePurpose
from app.schemas.common import Message
from app.schemas.user import UserRead, UserUpdate
from app.services.storage import storage

router = APIRouter(prefix="/users", tags=["User Profile"])


def user_response(user) -> UserRead:
    data = UserRead.model_validate(user)
    if user.profile_picture_key:
        data.profile_picture_url = "/api/v1/users/me/profile-picture"
    return data


@router.get("/me", response_model=UserRead)
async def get_profile(current_user: CurrentUser) -> UserRead:
    return user_response(current_user)


@router.patch("/me", response_model=UserRead)
async def update_profile(payload: UserUpdate, current_user: CurrentUser, db: DbSession) -> UserRead:
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(current_user, field, value.strip() if isinstance(value, str) else value)
    await db.commit()
    await db.refresh(current_user)
    return user_response(current_user)


@router.put("/me/profile-picture", response_model=UserRead)
async def update_profile_picture(
    current_user: CurrentUser,
    db: DbSession,
    image: UploadFile = File(...),
) -> UserRead:
    old_key = current_user.profile_picture_key
    stored = await storage.save_image(current_user.id, ImagePurpose.PROFILE, image)
    asset = ImageAsset(
        user_id=current_user.id,
        purpose=ImagePurpose.PROFILE,
        storage_key=stored.key,
        content_type=stored.content_type,
        byte_size=stored.byte_size,
        sha256=stored.sha256,
    )
    db.add(asset)
    current_user.profile_picture_key = stored.key
    await db.commit()
    if old_key:
        storage.delete(old_key)
    await db.refresh(current_user)
    return user_response(current_user)


@router.get("/me/profile-picture")
async def get_profile_picture(current_user: CurrentUser, db: DbSession) -> FileResponse:
    if not current_user.profile_picture_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile picture not found")
    asset = await db.scalar(
        select(ImageAsset).where(ImageAsset.storage_key == current_user.profile_picture_key)
    )
    path: Path = storage.path_for(current_user.profile_picture_key)
    if asset is None or not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile picture not found")
    return FileResponse(path, media_type=asset.content_type, filename="profile-picture")


@router.delete("/me/profile-picture", response_model=Message)
async def delete_profile_picture(current_user: CurrentUser, db: DbSession) -> Message:
    if current_user.profile_picture_key:
        storage.delete(current_user.profile_picture_key)
        current_user.profile_picture_key = None
        await db.commit()
    return Message(message="Profile picture removed")
