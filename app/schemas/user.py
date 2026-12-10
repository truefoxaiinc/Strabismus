import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    gender: str | None
    country: str | None
    date_of_birth: date | None
    profile_picture_url: str | None = None
    is_verified: bool
    created_at: datetime
    updated_at: datetime


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    gender: str | None = Field(default=None, max_length=50)
    country: str | None = Field(default=None, max_length=100)
    date_of_birth: date | None = None
