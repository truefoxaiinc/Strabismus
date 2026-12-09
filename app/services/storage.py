import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status
from PIL import Image, UnidentifiedImageError

from app.core.config import settings
from app.models.image import ImagePurpose

ALLOWED_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
IMAGE_FORMAT_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


@dataclass(frozen=True)
class StoredFile:
    key: str
    content_type: str
    byte_size: int
    sha256: str


class LocalPrivateStorage:
    """Private filesystem adapter. Replace with an S3-compatible adapter in clustered deployments."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

    async def save_image(self, user_id: UUID, purpose: ImagePurpose, upload: UploadFile) -> StoredFile:
        suffix = ALLOWED_IMAGE_TYPES.get(upload.content_type or "")
        if suffix is None:
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "JPEG, PNG or WebP required")

        data = await upload.read(settings.max_upload_bytes + 1)
        if not data or len(data) > settings.max_upload_bytes:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Image exceeds size limit")

        try:
            from io import BytesIO

            with Image.open(BytesIO(data)) as image:
                detected_content_type = IMAGE_FORMAT_TYPES.get(image.format or "")
                image.verify()
        except (UnidentifiedImageError, OSError) as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid image content") from exc
        if detected_content_type != upload.content_type:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Image type does not match its content",
            )

        relative = Path(str(user_id)) / purpose.value / f"{uuid4().hex}{suffix}"
        target = (self.root / relative).resolve()
        if self.root not in target.parents:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid storage path")
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        target.write_bytes(data)
        os.chmod(target, 0o600)
        return StoredFile(
            key=str(relative),
            content_type=upload.content_type or "application/octet-stream",
            byte_size=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        )

    def path_for(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise ValueError("Invalid storage key")
        return path

    def delete(self, key: str) -> None:
        self.path_for(key).unlink(missing_ok=True)


storage = LocalPrivateStorage(settings.upload_dir)
