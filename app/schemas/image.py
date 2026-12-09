import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.image import ImagePurpose


class ImageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    purpose: ImagePurpose
    content_type: str
    byte_size: int
    expires_at: datetime | None
    created_at: datetime
