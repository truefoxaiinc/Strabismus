import math
import uuid

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession
from app.models.image import ImageAsset
from app.models.result import ScreeningResult
from app.schemas.common import PageMeta
from app.schemas.result import ResultCreate, ResultPage, ResultRead

router = APIRouter(prefix="/results", tags=["Screening Results"])


@router.post("", response_model=ResultRead, status_code=status.HTTP_201_CREATED)
async def create_result(
    payload: ResultCreate,
    current_user: CurrentUser,
    db: DbSession,
) -> ScreeningResult:
    if payload.image_id:
        image = await db.scalar(
            select(ImageAsset).where(
                ImageAsset.id == payload.image_id,
                ImageAsset.user_id == current_user.id,
            )
        )
        if image is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Image not found")
    result = ScreeningResult(user_id=current_user.id, **payload.model_dump())
    db.add(result)
    await db.commit()
    await db.refresh(result)
    return result


@router.get("/latest", response_model=ResultRead)
async def latest_result(current_user: CurrentUser, db: DbSession) -> ScreeningResult:
    result = await db.scalar(
        select(ScreeningResult)
        .where(ScreeningResult.user_id == current_user.id)
        .order_by(ScreeningResult.created_at.desc())
        .limit(1)
    )
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No results found")
    return result


@router.get("/{result_id}", response_model=ResultRead)
async def get_result(
    result_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbSession,
) -> ScreeningResult:
    result = await db.scalar(
        select(ScreeningResult).where(
            ScreeningResult.id == result_id,
            ScreeningResult.user_id == current_user.id,
        )
    )
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Result not found")
    return result


@router.get("", response_model=ResultPage)
async def result_history(
    current_user: CurrentUser,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ResultPage:
    total = await db.scalar(
        select(func.count()).select_from(ScreeningResult).where(ScreeningResult.user_id == current_user.id)
    )
    items = list(
        (
            await db.scalars(
                select(ScreeningResult)
                .where(ScreeningResult.user_id == current_user.id)
                .order_by(ScreeningResult.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
    )
    total = total or 0
    return ResultPage(
        items=[ResultRead.model_validate(item) for item in items],
        meta=PageMeta(
            page=page,
            page_size=page_size,
            total=total,
            pages=math.ceil(total / page_size) if total else 0,
        ),
    )
