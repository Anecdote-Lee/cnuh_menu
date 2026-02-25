# 충남대병원 식단 웹

모바일 친화 웹에서 충남대병원 식단 메뉴를 조회하는 프로젝트입니다.

- **백엔드**: FastAPI
- **DB**: PostgreSQL (async, asyncpg)
- **프론트**: Tailwind CSS (CDN), 반응형 단일 페이지 (일별 / 주간 / 월간 뷰)
- **메뉴 수집**: 이미지 파일 → 네이버 클로바 OCR → 파싱 후 DB 저장

## 요구 사항

- Python 3.10+
- PostgreSQL
- 네이버 클로바 OCR API 키 (메뉴 이미지 수집 시)

## 실행 방법

```bash
# 프로젝트 루트에서
cd cnuhmenu

# 가상환경 권장
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

# 의존성 설치
pip install -r requirements.txt

# 환경 변수 설정 (.env.example 참고 후 .env 생성)
# DATABASE_URL, NAVER_OCR_INVOKE_URL, NAVER_X_OCR_SECRET 등

# DB 테이블 생성
python init_db.py

# (선택) 메뉴 이미지를 data/에 넣은 뒤 OCR → DB 적재
python ocr_db.py

# 서버 실행
./run.sh
# 또는: uvicorn app.main:app --host 0.0.0.0 --port 8000
```

브라우저에서 `http://localhost:8000` 접속.

## 환경 변수

| 변수 | 설명 | 기본값 |
|------|------|--------|
| `DATABASE_URL` | PostgreSQL 연결 문자열 | `postgresql+asyncpg://postgres:postgres@localhost:5432/cnuhmenu` |
| `NAVER_OCR_INVOKE_URL` | 네이버 클로바 OCR API URL | (필수: OCR 사용 시) |
| `NAVER_X_OCR_SECRET` | 네이버 클로바 OCR Secret | (필수: OCR 사용 시) |

`.env.example`을 복사해 `.env`를 만들고 값을 채우면 됩니다.

## 데이터 수집 (OCR)

1. 병원 식단표 이미지(예: `2-1.jpg`, `2-2.jpg`, `2-3.jpg`)를 `data/` 폴더에 넣습니다.
2. `python ocr_db.py`를 실행하면 Naver Clova OCR로 텍스트를 추출하고, 표 구조를 파싱해 DB에 저장합니다.
3. OCR 결과는 `data/ocr_cache/`에 캐시되어 동일 이미지 재실행 시 API 비용이 발생하지 않습니다.

## API

| 메서드 | 경로 | 설명 |
|--------|------|------|
| GET | `/api/menus/day?target_date=YYYY-MM-DD` | 해당 날짜 조식/중식/석식/샐러드 |
| GET | `/api/menus/week?from_date=YYYY-MM-DD` | 한 주 치 식단 |
| GET | `/api/menus/images?year=YYYY&month=M` | 해당 월 메뉴 이미지 목록 |
| GET | `/api/menus/images/{image_id}/file` | 이미지 파일 스트리밍 |

## DB 구조

- **menus**: 날짜(`menu_date`), 끼니(`meal_type`: breakfast/lunch/dinner/salad), 제목(`title`), 이미지(`menu_image_id`)
- **menu_items**: 메뉴 ID, 카테고리(밥/국/반찬 등), 메뉴명, 정렬 순서
- **menu_images**: 이미지 파일 경로, 연/월, OCR 원본 등

## 라이선스

이 프로젝트는 충남대학교병원과 무관한 개인/교육 목적일 수 있습니다. 식단 데이터 활용 시 해당 기관 정책을 확인하세요.
