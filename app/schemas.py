from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class MenuItemBase(BaseModel):
    category: str | None = None
    name: str
    sort_order: int = 0


class MenuItemCreate(MenuItemBase):
    pass


class MenuItemResponse(MenuItemBase):
    id: int
    menu_id: int

    model_config = ConfigDict(from_attributes=True)


class MenuBase(BaseModel):
    menu_date: date
    meal_type: str
    title: str | None = None


class MenuCreate(MenuBase):
    items: list[MenuItemBase] = []


class MenuResponse(MenuBase):
    id: int
    items: list[MenuItemResponse] = []
    menu_image_id: int | None = None

    model_config = ConfigDict(from_attributes=True)


class DayMenuSummary(BaseModel):
    """하루 식단 요약 (조/중/석 + 샐러드도시락)."""
    menu_date: date
    breakfast: MenuResponse | None = None
    lunch: MenuResponse | None = None
    dinner: MenuResponse | None = None
    salad: MenuResponse | None = None  # 샐러드도시락(중식)


# ---------- 식단표 이미지 / OCR 출처 ----------


class MenuImageBase(BaseModel):
    file_path: str
    file_name: str
    year: int
    month: int
    page_or_section: str | None = None


class MenuImageCreate(MenuImageBase):
    raw_ocr_response: dict[str, Any] | None = None


class MenuImageResponse(MenuImageBase):
    id: int
    processed_at: datetime
    menu_count: int
    raw_ocr_response: dict[str, Any] | None = None

    model_config = ConfigDict(from_attributes=True)


class MenuImageListResponse(MenuImageBase):
    """목록용 (raw_ocr 제외)."""
    id: int
    processed_at: datetime
    menu_count: int

    model_config = ConfigDict(from_attributes=True)
