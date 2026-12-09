import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, DateTime, Enum, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.user import User


class AlignmentStatus(StrEnum):
    ORTHOTROPIC = "orthotropic"
    POSSIBLE_MISALIGNMENT = "possible_misalignment"
    UNABLE_TO_ASSESS = "unable_to_assess"


class DeviationType(StrEnum):
    HORIZONTAL = "horizontal"
    VERTICAL = "vertical"
    UNDETERMINED = "undetermined"
    NONE = "none"


class ScreeningResult(Base):
    __tablename__ = "screening_results"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    image_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("image_assets.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[AlignmentStatus] = mapped_column(Enum(AlignmentStatus), index=True)
    deviation_type: Mapped[DeviationType] = mapped_column(Enum(DeviationType))
    subtype: Mapped[str | None] = mapped_column(String(50), nullable=True)
    affected_eye: Mapped[str | None] = mapped_column(String(30), nullable=True)
    dx: Mapped[float | None] = mapped_column(Float, nullable=True)
    dy: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    image_quality: Mapped[str] = mapped_column(String(30), default="acceptable")
    requires_professional_review: Mapped[bool] = mapped_column(Boolean, default=False)
    algorithm_version: Mapped[str] = mapped_column(String(50))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )

    user: Mapped["User"] = relationship(back_populates="results")
