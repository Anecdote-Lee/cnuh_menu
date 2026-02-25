"""
DB 테이블 생성 및 샘플 식단 데이터 삽입.
실행: python init_db.py (프로젝트 루트에서)
"""
import asyncio
from datetime import date
from pathlib import Path

from app.database import Base, engine, AsyncSessionLocal
from app.models import Menu, MenuImage, MenuItem


async def create_tables():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def _sample_items():
    """오늘 기준 샘플 끼니 데이터."""
    return [
        ("breakfast", "조식", [
            ("밥", "현미밥", 0),
            ("국", "된장국", 1),
            ("반찬", "계란말이", 2),
            ("반찬", "시금치나물", 3),
            ("반찬", "김치", 4),
        ]),
        ("lunch", "중식", [
            ("밥", "잡곡밥", 0),
            ("국", "미역국", 1),
            ("반찬", "제육볶음", 2),
            ("반찬", "두부조림", 3),
            ("반찬", "배추김치", 4),
            ("후식", "사과", 5),
        ]),
        ("dinner", "석식", [
            ("밥", "흰밥", 0),
            ("국", "동태탕", 1),
            ("반찬", "고등어구이", 2),
            ("반찬", "콩나물무침", 3),
            ("반찬", "깍두기", 4),
        ]),
    ]


async def seed_sample_menus():
    """충남대병원 스타일 샘플 식단 데이터 (오늘 포함 전후 2일)."""
    from datetime import timedelta
    async with AsyncSessionLocal() as session:
        today = date.today()
        for day_delta in range(-2, 3):
            menu_date = today + timedelta(days=day_delta)
            for meal_type, title, items in _sample_items():
                menu = Menu(menu_date=menu_date, meal_type=meal_type, title=title)
                session.add(menu)
                await session.flush()
                for cat, name, order in items:
                    session.add(MenuItem(menu_id=menu.id, category=cat, name=name, sort_order=order))
        await session.commit()


async def main():
    import sys
    root = Path(__file__).resolve().parent
    import os
    os.chdir(root)
    await create_tables()
    if "--no-seed" not in sys.argv:
        await seed_sample_menus()
        print("DB 초기화 및 샘플 데이터 삽입 완료 (PostgreSQL)")
    else:
        print("DB 테이블만 생성 완료 (샘플 없음). 이제 python ocr_db.py 로 OCR 후 저장하세요.")


if __name__ == "__main__":
    asyncio.run(main())
