import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.result import AlignmentStatus, DeviationType
from app.schemas.common import PageMeta


class ResultCreate(BaseModel):
    image_id: uuid.UUID | None = None
    status: AlignmentStatus
    deviation_type: DeviationType
    subtype: str | None = Field(default=None, max_length=50)
    affected_eye: str | None = Field(default=None, max_length=30)
    dx: float | None = None
    dy: float | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    image_quality: str = Field(default="acceptable", max_length=30)
    requires_professional_review: bool = False
    algorithm_version: str = Field(max_length=50)
    details: dict = Field(default_factory=dict)


class ResultRead(ResultCreate):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime


class ResultPage(BaseModel):
    items: list[ResultRead]
    meta: PageMeta
