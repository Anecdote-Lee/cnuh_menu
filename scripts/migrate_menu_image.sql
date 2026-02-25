-- 기존 DB에 menu_images 테이블 및 menus.menu_image_id 컬럼 추가
-- DBeaver 또는 psql에서 실행: \i scripts/migrate_menu_image.sql

-- 1) menu_images 테이블 (없으면 생성은 Python init_db 또는 아래 CREATE로)
CREATE TABLE IF NOT EXISTS menu_images (
    id SERIAL PRIMARY KEY,
    file_path VARCHAR(500) NOT NULL,
    file_name VARCHAR(255) NOT NULL,
    year INTEGER NOT NULL,
    month INTEGER NOT NULL,
    page_or_section VARCHAR(50),
    raw_ocr_response JSONB,
    processed_at TIMESTAMP NOT NULL,
    menu_count INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_menu_images_file_name ON menu_images (file_name);
CREATE INDEX IF NOT EXISTS ix_menu_images_year ON menu_images (year);
CREATE INDEX IF NOT EXISTS ix_menu_images_month ON menu_images (month);

-- 2) menus에 menu_image_id 컬럼 추가
ALTER TABLE menus
ADD COLUMN IF NOT EXISTS menu_image_id INTEGER
REFERENCES menu_images(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS ix_menus_menu_image_id ON menus (menu_image_id);
