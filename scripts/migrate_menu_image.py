#!/usr/bin/env python3
"""
기존 DB에 menu_images 테이블 및 menus.menu_image_id 컬럼 추가.
한 번만 실행: python scripts/migrate_menu_image.py (프로젝트 루트에서)
"""
import asyncio
import os

# 프로젝트 루트를 path에 추가
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text
from app.database import engine
from app.models import Base, MenuImage  # 모델 로드로 metadata 등록


async def migrate():
    async with engine.begin() as conn:
        # menu_images 테이블 생성 (이미 있으면 무시)
        await conn.run_sync(lambda sync_conn: Base.metadata.create_all(sync_conn))
        # PostgreSQL: menus에 menu_image_id 컬럼 없으면 추가
        await conn.execute(text("""
            ALTER TABLE menus
            ADD COLUMN IF NOT EXISTS menu_image_id INTEGER
            REFERENCES menu_images(id) ON DELETE SET NULL
        """))
    print("migrate_menu_image: 완료 (menu_images 테이블 및 menus.menu_image_id 확인)")


if __name__ == "__main__":
    asyncio.run(migrate())
