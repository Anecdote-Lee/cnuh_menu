from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models import Menu, MenuImage, MenuItem
from app.schemas import MenuResponse, DayMenuSummary, MenuImageListResponse
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/menus", tags=["menus"])
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


@router.get("/day", response_model=DayMenuSummary)
async def get_day_menus(
    target_date: date | None = Query(None, description="조회할 날짜 (YYYY-MM-DD)"),
    db: AsyncSession = Depends(get_db),
) -> DayMenuSummary:
    """특정 날짜의 조식/중식/석식 전체 조회."""
    if target_date is None:
        target_date = date.today()

    result = await db.execute(
        select(Menu)
        .where(Menu.menu_date == target_date)
        .options(selectinload(Menu.items))
        .order_by(Menu.meal_type)
    )
    menus = result.scalars().all()

    by_type = {m.meal_type: MenuResponse.model_validate(m) for m in menus}
    return DayMenuSummary(
        menu_date=target_date,
        breakfast=by_type.get("breakfast"),
        lunch=by_type.get("lunch"),
        dinner=by_type.get("dinner"),
        salad=by_type.get("salad"),
    )


@router.get("/week", response_model=list[DayMenuSummary])
async def get_week_menus(
    from_date: date | None = Query(None, description="시작일"),
    db: AsyncSession = Depends(get_db),
) -> list[DayMenuSummary]:
    """한 주 치 식단 조회 (기본: 오늘부터 7일)."""
    start = from_date or date.today()
    days: list[DayMenuSummary] = []

    for day_offset in range(7):
        d = start + timedelta(days=day_offset)
        result = await db.execute(
            select(Menu)
            .where(Menu.menu_date == d)
            .options(selectinload(Menu.items))
            .order_by(Menu.meal_type)
        )
        menus = result.scalars().all()
        by_type = {m.meal_type: MenuResponse.model_validate(m) for m in menus}
        days.append(
            DayMenuSummary(
                menu_date=d,
                breakfast=by_type.get("breakfast"),
                lunch=by_type.get("lunch"),
                dinner=by_type.get("dinner"),
                salad=by_type.get("salad"),
            )
        )
    return days


@router.get("/images", response_model=list[MenuImageListResponse])
async def list_menu_images(
    year: int | None = Query(None, description="연도"),
    month: int | None = Query(None, description="월"),
    db: AsyncSession = Depends(get_db),
) -> list[MenuImageListResponse]:
    """월간 식단표용 이미지 목록. year/month 없으면 전체."""
    q = select(MenuImage).order_by(MenuImage.year.desc(), MenuImage.month.desc(), MenuImage.id)
    if year is not None:
        q = q.where(MenuImage.year == year)
    if month is not None:
        q = q.where(MenuImage.month == month)
    result = await db.execute(q)
    images = result.scalars().all()
    return [MenuImageListResponse.model_validate(m) for m in images]


@router.get("/images/{image_id}/file")
async def get_menu_image_file(
    image_id: int,
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """식단표 원본 이미지 파일 반환."""
    result = await db.execute(select(MenuImage).where(MenuImage.id == image_id))
    img = result.scalar_one_or_none()
    if not img:
        raise HTTPException(status_code=404, detail="이미지를 찾을 수 없습니다.")
    path = PROJECT_ROOT / img.file_path.strip().lstrip("./")
    if not path.exists():
        raise HTTPException(status_code=404, detail="이미지 파일이 없습니다.")
    return FileResponse(path, media_type="image/jpeg")


@router.get("/{menu_id}", response_model=MenuResponse)
async def get_menu(
    menu_id: int,
    db: AsyncSession = Depends(get_db),
) -> MenuResponse:
    """단일 식단(끼니) 상세 조회."""
    result = await db.execute(
        select(Menu)
        .where(Menu.id == menu_id)
        .options(selectinload(Menu.items))
    )
    menu = result.scalar_one_or_none()
    if not menu:
        raise HTTPException(status_code=404, detail="식단을 찾을 수 없습니다.")
    return MenuResponse.model_validate(menu)
