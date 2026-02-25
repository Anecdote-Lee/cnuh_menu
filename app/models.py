from datetime import date, datetime
from typing import Any

from sqlalchemy import String, Date, DateTime, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class MenuImage(Base):
    """식단표 원본 이미지 및 OCR 메타정보. 한 이미지에서 여러 Menu가 추출될 수 있음."""
    __tablename__ = "menu_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)  # 저장 경로 또는 원본 경로
    file_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)  # e.g. 2-1.jpg
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    month: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    page_or_section: Mapped[str | None] = mapped_column(String(50), nullable=True)  # e.g. "2-1", "1/3"
    raw_ocr_response: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)  # 재파싱용
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    menu_count: Mapped[int] = mapped_column(Integer, default=0)  # 이 이미지에서 추출된 메뉴 수

    menus: Mapped[list["Menu"]] = relationship(
        "Menu",
        back_populates="menu_image",
        cascade="save-update",
    )


class Menu(Base):
    """식단 메인 (날짜별/끼니별)."""
    __tablename__ = "menus"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    menu_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    meal_type: Mapped[str] = mapped_column(String(20), nullable=False)  # breakfast, lunch, dinner
    title: Mapped[str] = mapped_column(String(100), nullable=True)  # e.g. "조식", "중식", "석식"
    menu_image_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("menu_images.id", ondelete="SET NULL"), nullable=True, index=True
    )

    menu_image: Mapped["MenuImage | None"] = relationship("MenuImage", back_populates="menus")
    items: Mapped[list["MenuItem"]] = relationship(
        "MenuItem",
        back_populates="menu",
        order_by="MenuItem.sort_order",
        cascade="all, delete-orphan",
    )


class MenuItem(Base):
    """식단 메뉴 항목 (반찬, 국, 밥 등)."""
    __tablename__ = "menu_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    menu_id: Mapped[int] = mapped_column(Integer, ForeignKey("menus.id", ondelete="CASCADE"), nullable=False)
    category: Mapped[str | None] = mapped_column(String(50), nullable=True)  # e.g. "밥", "국", "반찬"
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    menu: Mapped["Menu"] = relationship("Menu", back_populates="items")
