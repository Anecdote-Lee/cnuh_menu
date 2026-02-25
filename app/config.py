"""앱 설정. 환경 변수 또는 .env 파일로 오버라이드."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # PostgreSQL: postgresql+asyncpg://user:password@host:5432/dbname
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/cnuhmenu"

    # 네이버 클로바 OCR (환경 변수: NAVER_OCR_INVOKE_URL, NAVER_X_OCR_SECRET)
    naver_ocr_invoke_url: str = ""
    naver_x_ocr_secret: str = ""


settings = Settings()
