"""
네이버 클로바 OCR로 식단표 이미지에서 텍스트 추출 후 DB(PostgreSQL)에 저장.

동작: 이미지 안의 표만 사용. 가로축(1/11/21, 2/12/22 …) = 날짜 열, 세로축 = 아침/점심/저녁.
     (열, 행) 셀 = 해당 날짜들×해당 끼니 식단. 연·월은 표/제목의 'N월'에서 추출, 없으면 파일명 fallback.

실행: python ocr_db.py [이미지경로 ...]
환경 변수: NAVER_OCR_INVOKE_URL, NAVER_X_OCR_SECRET (또는 .env)
"""
import asyncio
import json
import re
import uuid
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx

from app.config import settings
from app.database import AsyncSessionLocal
from app.models import Menu, MenuImage, MenuItem

# .env 로드는 config에서 이미 함
NAVER_OCR_INVOKE_URL = settings.naver_ocr_invoke_url or ""
NAVER_X_OCR_SECRET = settings.naver_x_ocr_secret or ""

# OCR 결과 캐시 디렉터리 (같은 이미지는 재실행 시 API 호출 없이 캐시 사용)
OCR_CACHE_DIR = Path(__file__).resolve().parent / "data" / "ocr_cache"


def _get_text_with_position(fields: list[dict]) -> list[tuple[str, float, float]]:
    """OCR fields에서 (텍스트, y중심, x중심) 리스트 추출. 좌표 없으면 순서대로 (텍스트, 행인덱스, 0)."""
    result: list[tuple[str, float, float]] = []
    for i, field in enumerate(fields):
        text = (field.get("inferText") or field.get("value") or "").strip()
        if not text:
            continue
        # boundingPolys 또는 boundingPoly.vertices
        verts: list[dict] = []
        for poly in field.get("boundingPolys") or []:
            verts.extend(poly.get("vertices") or [])
        if not verts and field.get("boundingPoly"):
            verts = field.get("boundingPoly", {}).get("vertices") or []
        if verts:
            y_center = sum(v.get("y", 0) for v in verts) / len(verts)
            x_center = sum(v.get("x", 0) for v in verts) / len(verts)
            result.append((text, y_center, x_center))
        else:
            result.append((text, float(i), 0.0))
    return result


def _normalize_ocr_to_fields(ocr_data: dict) -> list[dict]:
    """다양한 OCR 응답 형식을 images[0].fields 형태로 통일."""
    if not ocr_data:
        return []
    # 형식 1: images[].fields[] (클로바 문서 OCR)
    images = ocr_data.get("images") or []
    if images:
        img = images[0]
        fields = img.get("fields") or []
        if fields:
            return fields
    # 형식 2: listOfInferTexts + listOfBoundingBoxes (general 등)
    texts = ocr_data.get("listOfInferTexts") or ocr_data.get("inferTexts") or []
    boxes = ocr_data.get("listOfBoundingBoxes") or ocr_data.get("boundingBoxes") or []
    if not texts:
        return []
    out = []
    for i, t in enumerate(texts):
        if isinstance(t, dict):
            value = (t.get("value") or t.get("inferText") or "").strip()
        else:
            value = str(t).strip()
        if not value:
            continue
        field: dict = {"inferText": value, "value": value}
        if i < len(boxes):
            b = boxes[i] if isinstance(boxes[i], dict) else {}
            # x1,y1, x2,y2, x3,y3, x4,y4 → vertices 형태로 변환
            xs = [b.get("x1"), b.get("x2"), b.get("x3"), b.get("x4")]
            ys = [b.get("y1"), b.get("y2"), b.get("y3"), b.get("y4")]
            if any(x is not None for x in xs) and any(y is not None for y in ys):
                field["boundingPolys"] = [{"vertices": [{"x": x or 0, "y": y or 0} for x, y in zip(xs, ys)]}]
        out.append(field)
    return out


# 끼니 구분 키워드 (충남대병원 상차림표: 아침/점심/저녁)
MEAL_HEADERS = {"조식", "중식", "석식", "아침", "점심", "저녁", "breakfast", "lunch", "dinner"}
MEAL_TYPE_MAP = {"조식": "breakfast", "아침": "breakfast", "중식": "lunch", "점심": "lunch", "석식": "dinner", "저녁": "dinner"}
# 메뉴 카테고리: 우선순위대로 매칭 (밥/죽→밥, 국/탕/찌개→국, 깍두기→김치 등)
CATEGORY_KEYWORDS = ("밥", "국", "반찬", "후식", "김치", "찌개", "탕", "샐러드도시락")
# 날짜 패턴: "1/11/21", "9/19", "5/12/19/26" 등
DATE_PATTERN = re.compile(r"\d+")
# 표 제목에서 연·월 추출용 (예: "2월", "2026")
MONTH_PATTERN = re.compile(r"(\d{1,2})\s*월")
YEAR_PATTERN = re.compile(r"20\d{2}")
# 요일 등 날짜가 아닌 텍스트 제거용
DAY_OF_WEEK = {"일", "월", "화", "수", "목", "금", "토"}


def _infer_category(name: str) -> str | None:
    """메뉴명으로 카테고리 추론. 밥/죽→밥, 국/탕/찌개→국, 깍두기→김치 등."""
    if not name or not name.strip():
        return None
    n = name.strip()
    if "깍두기" in n:
        return "김치"
    if "밥" in n or "죽" in n:
        return "밥"
    if "국" in n or "탕" in n or "찌개" in n:
        return "국"
    for kw in CATEGORY_KEYWORDS:
        if kw in n or n.startswith(kw):
            return kw
    return None


def _parse_date_cell(cell_text: str, month: int) -> list[int]:
    """한 셀 텍스트에서 날짜(일)만 추출. 예: '1/11/21 일/수/토' → [1, 11, 21]."""
    nums = [int(m) for m in DATE_PATTERN.findall(cell_text) if m]
    days = [n for n in nums if 1 <= n <= 31]
    return days


def _is_date_header_cell(cell_text: str) -> bool:
    """셀이 '1/11/21' 형태의 날짜 열 헤더인지 엄격하게 검사"""
    s = (cell_text or "").strip()
    # 💡 [핵심] 반드시 슬래시(/)가 포함되어 있어야 함 ("11:20" 같은 시간 오인 방지)
    if "/" not in s:
        return False
    if not s or len(s) > 20:
        return False
    days = _parse_date_cell(s, 1)
    return len(days) >= 2


def _infer_year_month_from_ocr(text_pos: list[tuple[str, float, float]], fallback: date) -> tuple[int, int]:
    """
    OCR 텍스트에서 표의 연·월 추출. (예: '2월 상차림표' → 2월, '2026' → 연도)
    표에 없으면 fallback의 연·월 사용. 파일명이 아닌 이미지 안 표/제목 기준.
    """
    full_text = " ".join(t[0] for t in text_pos).strip()
    year = fallback.year
    month = fallback.month
    ym = MONTH_PATTERN.search(full_text)
    if ym:
        m = int(ym.group(1))
        if 1 <= m <= 12:
            month = m
    yy = YEAR_PATTERN.search(full_text)
    if yy:
        y = int(yy.group(0))
        if 2000 <= y <= 2100:
            year = y
    return year, month


def _build_grid(text_pos: list[tuple[str, float, float]], row_delta: float = 28.0, col_delta: float = 80.0) -> list[list[list[str]]]:
    """(텍스트, y, x) 리스트를 2D 그리드로 변환. grid[행][열] = 해당 셀의 텍스트 리스트."""
    if not text_pos:
        return []
    text_pos = sorted(text_pos, key=lambda t: (t[1], t[2]))
    rows: list[list[tuple[str, float, float]]] = []
    current_y = None
    current: list[tuple[str, float, float]] = []
    for item in text_pos:
        text, y, x = item
        if current_y is None or abs(y - current_y) <= row_delta:
            current.append(item)
            if current_y is None:
                current_y = y
        else:
            if current:
                rows.append(current)
            current = [item]
            current_y = y
    if current:
        rows.append(current)

    grid: list[list[list[str]]] = []
    for row_items in rows:
        row_items_sorted = sorted(row_items, key=lambda t: t[2])
        cells: list[list[str]] = []
        current_x = None
        cell: list[str] = []
        for text, _y, x in row_items_sorted:
            if current_x is None or abs(x - current_x) <= col_delta:
                cell.append(text)
                if current_x is None:
                    current_x = x
            else:
                if cell:
                    cells.append(cell)
                cell = [text]
                current_x = x
        if cell:
            cells.append(cell)
        grid.append(cells)
    return grid


def _merge_continuation_parts(cell_texts: list[str]) -> list[str]:
    """OCR이 줄 나눠 인식한 '새우튀김샐러드', '&크리미양파드레싱' → '새우튀김샐러드&크리미양파드레싱' 하나로 합침."""
    merged: list[str] = []
    for raw in cell_texts:
        raw = raw.strip()
        if not raw:
            continue
        if merged and (raw.startswith("&") or raw.startswith("+")):
            merged[-1] = merged[-1] + raw
        else:
            merged.append(raw)
    return merged


def _cells_to_items(cell_texts: list[str]) -> list[dict[str, Any]]:
    """한 셀 내 텍스트 리스트를 메뉴 항목 리스트로. '무밥&양념장' 등은 한 항목으로 그대로 유지."""
    cell_texts = _merge_continuation_parts(cell_texts)
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in cell_texts:
        raw = raw.strip()
        if not raw or raw in MEAL_HEADERS or len(raw) <= 1:
            continue
        raw_chars = raw.replace("/", "").replace(" ", "").replace(",", "")
        if raw_chars and set(raw_chars).issubset(DAY_OF_WEEK):
            continue
        if raw in seen:
            continue
        seen.add(raw)
        items.append({"category": _infer_category(raw), "name": raw, "sort_order": len(items)})
    return items

def parse_ocr_response(ocr_data: dict, fallback_date: date) -> list[dict[str, Any]]:
    if not ocr_data or not ocr_data.get("images"):
        return []
    if ocr_data["images"][0].get("inferResult") == "FAILURE":
        return []

    fields = _normalize_ocr_to_fields(ocr_data)
    text_pos = _get_text_with_position(fields)
    if not text_pos:
        return []

    year, month = _infer_year_month_from_ocr(text_pos, fallback_date)

    full_text_joined = "".join([t[0].replace(" ", "") for t in text_pos])
    is_salad_table = "샐러드도시락" in full_text_joined and "월~금요일" in full_text_joined

    raw_date_anchors = []
    for text, y, x in text_pos:
        if _is_date_header_cell(text):
            days = _parse_date_cell(text, month)
            if days:
                raw_date_anchors.append((days, x, y))

    raw_date_anchors.sort(key=lambda item: item[2])
    date_anchors = []
    if raw_date_anchors:
        header_y_ref = raw_date_anchors[0][2] 
        for item in raw_date_anchors:
            if abs(item[2] - header_y_ref) < 40: 
                date_anchors.append(item)

    date_anchors.sort(key=lambda item: item[1])

    if not date_anchors:
        return _fallback_parse_simple(text_pos, fallback_date)
        
    if len(date_anchors) > 1:
        avg_col_width = (date_anchors[-1][1] - date_anchors[0][1]) / (len(date_anchors) - 1)
    else:
        avg_col_width = 150.0 

    date_header_y = sum(item[2] for item in date_anchors) / len(date_anchors)

    footer_y = float('inf')
    if is_salad_table:
        footer_keywords = ["월~금요일", "5일주기", "식단구성", "수급상황", "본관직원식당", "선착순", "조기마감", "유동적", "샐러드도시락은", "개수는"]
        for t, y, x in text_pos:
            if y > date_header_y + 50:
                if any(kw in t.replace(" ", "") for kw in footer_keywords):
                    if y < footer_y:
                        footer_y = y
    
    right_boundary = date_anchors[-1][1] + (avg_col_width * 0.55)

    meal_anchors = []
    if is_salad_table:
        meal_anchors = [("샐러드도시락", date_header_y + 10)]
    else:
        for text, y, x in text_pos:
            t = text.strip()
            if t in ["아침", "조식", "점심", "중식", "저녁", "석식"]:
                if x < 400:
                    meal_anchors.append((t, y))
        meal_anchors.sort(key=lambda item: item[1]) 

    if not meal_anchors:
        return _fallback_parse_simple(text_pos, fallback_date)

    row_bounds = []
    if is_salad_table:
        row_bounds.append(("샐러드도시락", date_header_y + 10, footer_y - 15 if footer_y != float('inf') else float('inf')))
    else:
        if len(meal_anchors) >= 2:
            H = meal_anchors[1][1] - meal_anchors[0][1]
        else:
            H = 200.0 

        for i in range(len(meal_anchors)):
            meal_name = meal_anchors[i][0]
            if i == 0:
                start_y = date_header_y + 10 
            else:
                start_y = meal_anchors[i][1] - (H * 0.55)
            
            if i < len(meal_anchors) - 1:
                end_y = meal_anchors[i+1][1] - (H * 0.55)
            else:
                end_y = float('inf')
                
            row_bounds.append((meal_name, start_y, end_y))

    parsed_grid = {m[0]: {i: [] for i in range(len(date_anchors))} for m in meal_anchors}

    ignore_keywords = [
        "ICU", "패스트트랙", "운영안내", "일반직원", "식사시간", "직원식당", "본관", "재활센터", 
        "조식운영", "석식", "대상", "내·외과계", "응급", "중환자실", "이동급식", "신경계", "대상자",
        "상이하오니", "참고하시길", "바랍니다" 
    ]

    for text, y, x in text_pos:
        t = text.strip()
        
        if not t or t in MEAL_HEADERS or _is_date_header_cell(t):
            continue
            
        # 💡 [철벽 방어 2] 텍스트를 순회할 때도 요일 묶음 조기 차단
        t_chars = t.replace("/", "").replace(" ", "").replace(",", "")
        if t_chars and set(t_chars).issubset(DAY_OF_WEEK):
            continue

        if x > right_boundary: 
            continue
            
        if y < date_header_y - 10:
            continue

        if is_salad_table and y >= footer_y - 15:
            continue

        if not is_salad_table and any(kw in t.replace(" ", "") for kw in ignore_keywords):
            continue

        target_meal = None
        for meal_name, start_y, end_y in row_bounds:
            if start_y <= y < end_y:
                target_meal = meal_name
                break
        
        target_date_idx = None
        min_dist = float('inf')
        
        allowed_dist = avg_col_width * 0.6 if not is_salad_table else avg_col_width * 0.8
        
        for i, (days, anchor_x, anchor_y) in enumerate(date_anchors):
            dist = abs(x - anchor_x)
            if dist < min_dist and dist < allowed_dist: 
                min_dist = dist
                target_date_idx = i

        if target_meal and target_date_idx is not None:
            parsed_grid[target_meal][target_date_idx].append((t, y))

    parsed_menus = []
    for meal_label, cols in parsed_grid.items():
        meal_type = "salad" if is_salad_table else MEAL_TYPE_MAP.get(meal_label, "lunch")
        final_title = "샐러드도시락(중식)" if is_salad_table else meal_label

        for col_idx, items_with_y in cols.items():
            if not items_with_y:
                continue
            
            items_with_y.sort(key=lambda item: item[1])
            sorted_texts = [item[0] for item in items_with_y]
            
            menu_items = _cells_to_items(sorted_texts)
            if not menu_items:
                continue
                
            target_days = date_anchors[col_idx][0]
            
            for day in target_days:
                try:
                    menu_date = date(year, month, day)
                    parsed_menus.append({
                        "menu_date": menu_date,
                        "meal_type": meal_type,
                        "title": final_title,
                        "items": menu_items,
                    })
                except ValueError:
                    continue

    return parsed_menus if parsed_menus else _fallback_parse_simple(text_pos, fallback_date)


def _fallback_parse_simple(text_pos: list[tuple[str, float, float]], fallback_date: date) -> list[dict[str, Any]]:
    """표 구조를 못 찾았을 때: 끼니 키워드 기준 블록 또는 전체를 하나의 중식으로."""
    ROW_DELTA = 25.0
    text_pos_sorted = sorted(text_pos, key=lambda t: (round(t[1] / ROW_DELTA) * ROW_DELTA, t[2]))
    parsed: list[dict[str, Any]] = []
    current_meal: str | None = None
    current_items: list[dict[str, Any]] = []

    def flush():
        nonlocal current_meal, current_items
        if current_meal and current_items:
            parsed.append({
                "menu_date": fallback_date,
                "meal_type": current_meal,
                "title": current_meal,
                "items": current_items,
            })
        current_meal = None
        current_items = []

    for text, _, _ in text_pos_sorted:
        t = text.strip()
        if not t:
            continue
        if t in MEAL_HEADERS:
            flush()
            current_meal = MEAL_TYPE_MAP.get(t, "lunch")
            continue
        if t in DAY_OF_WEEK or (len(t) <= 2 and t.isdigit()):
            continue
        current_items.append({"category": _infer_category(t), "name": t, "sort_order": len(current_items)})
    flush()
    if not parsed and text_pos:
        all_items = []
        for text, _, _ in text_pos_sorted:
            t = text.strip()
            if t and t not in MEAL_HEADERS and t not in DAY_OF_WEEK:
                all_items.append({"category": _infer_category(t), "name": t, "sort_order": len(all_items)})
        if all_items:
            parsed.append({"menu_date": fallback_date, "meal_type": "lunch", "title": "중식", "items": all_items})
    return parsed


def _ocr_cache_path(image_path: Path) -> Path:
    """이미지 경로에 대응하는 캐시 파일 경로. 파일명만 사용해 같은 이름이면 같은 캐시."""
    OCR_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return OCR_CACHE_DIR / f"{image_path.stem}.json"


def load_ocr_cache(image_path: Path) -> dict | None:
    """캐시에 OCR 결과가 있으면 로드, 없으면 None."""
    cache_file = _ocr_cache_path(image_path)
    if not cache_file.exists():
        return None
    try:
        with open(cache_file, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def save_ocr_cache(image_path: Path, ocr_result: dict) -> None:
    """OCR API 응답을 캐시 파일로 저장."""
    cache_file = _ocr_cache_path(image_path)
    try:
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(ocr_result, f, ensure_ascii=False, indent=None)
    except OSError as e:
        print(f"OCR 캐시 저장 실패: {e}")


async def request_naver_ocr(image_path: str | Path) -> dict | None:
    """네이버 OCR API 비동기 호출 (multipart/form-data)."""
    image_path = Path(image_path)
    if not image_path.exists():
        print(f"이미지 파일을 찾을 수 없습니다: {image_path}")
        return None
    if not NAVER_OCR_INVOKE_URL or not NAVER_X_OCR_SECRET:
        print("NAVER_OCR_INVOKE_URL, NAVER_X_OCR_SECRET 을 .env 에 설정해주세요.")
        return None

    suffix = image_path.suffix.lstrip(".")
    if suffix.lower() == "jpg":
        suffix = "jpeg"
    message = {
        "version": "V2",
        "requestId": str(uuid.uuid4()),
        "timestamp": int(time.time() * 1000),
        "images": [{"format": suffix or "jpg", "name": image_path.stem}],
    }
    data = {"message": json.dumps(message)}
    headers = {"X-OCR-SECRET": NAVER_X_OCR_SECRET.strip('"')}

    async with httpx.AsyncClient() as client:
        with open(image_path, "rb") as f:
            files = {"file": (image_path.name, f, f"image/{suffix or 'jpeg'}")}
            try:
                response = await client.post(
                    NAVER_OCR_INVOKE_URL.strip(),
                    headers=headers,
                    data=data,
                    files=files,
                    timeout=30.0,
                )
                response.raise_for_status()
                return response.json()
            except Exception as e:
                print(f"OCR 요청 중 에러: {e}")
                return None


async def save_to_db(
    parsed_menus: list[dict],
    target_date: date,
    *,
    image_path: Path | str | None = None,
    raw_ocr_response: dict | None = None,
) -> int:
    """파싱된 메뉴 리스트를 DB에 삽입. image_path/raw_ocr_response가 있으면 MenuImage를 만들고 메뉴에 연결.
    MenuImage의 year/month는 표에서 나온 파싱 결과(첫 메뉴 날짜) 기준으로 저장."""
    if not parsed_menus:
        return 0
    path = Path(image_path) if image_path else None
    # 표 기준 날짜: 첫 메뉴의 날짜로 이미지 메타(연·월) 설정
    first_menu_date = parsed_menus[0].get("menu_date")
    if isinstance(first_menu_date, date):
        ref_year, ref_month = first_menu_date.year, first_menu_date.month
    elif isinstance(first_menu_date, str):
        ref_year = int(first_menu_date[:4])
        ref_month = int(first_menu_date[5:7])
    else:
        ref_year, ref_month = target_date.year, target_date.month
    count = 0
    async with AsyncSessionLocal() as session:
        menu_image_id: int | None = None
        if path and path.name:
            menu_image = MenuImage(
                file_path=str(path),
                file_name=path.name,
                year=ref_year,
                month=ref_month,
                page_or_section=path.stem or None,
                raw_ocr_response=raw_ocr_response,
                processed_at=datetime.now(),
                menu_count=0,
            )
            session.add(menu_image)
            await session.flush()
            menu_image_id = menu_image.id

        for entry in parsed_menus:
            menu_date = entry.get("menu_date")
            if isinstance(menu_date, date):
                pass
            elif isinstance(menu_date, str):
                menu_date = datetime.strptime(menu_date[:10], "%Y-%m-%d").date()
            else:
                menu_date = target_date
            meal_type = entry.get("meal_type") or "lunch"
            title = entry.get("title") or meal_type
            items_data = entry.get("items") or []
            menu = Menu(
                menu_date=menu_date,
                meal_type=meal_type,
                title=title,
                menu_image_id=menu_image_id,
            )
            session.add(menu)
            await session.flush()
            for i, it in enumerate(items_data):
                name = it.get("name") or ""
                if not name:
                    continue
                category = it.get("category")
                sort_order = it.get("sort_order", i)
                session.add(MenuItem(menu_id=menu.id, category=category, name=name, sort_order=sort_order))
            count += 1

        if menu_image_id:
            menu_image = await session.get(MenuImage, menu_image_id)
            if menu_image:
                menu_image.menu_count = count
        await session.commit()
    return count


def _date_from_filename_or_today(path: Path, default: date) -> date:
    """표에서 연·월을 못 찾았을 때 사용할 fallback. 파일명에서 추출 (예: 2-1 → 2월, 20260201 → 2026-02-01)."""
    stem = path.stem
    # 2-1, 2_1, 021
    m = re.match(r"^(\d{1,2})[-_](\d{1,2})$", stem)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        try:
            return default.replace(month=month, day=day)
        except ValueError:
            pass
    m = re.match(r"^(\d{4})(\d{2})(\d{2})$", stem)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(y, mo, d)
        except ValueError:
            pass
    return default


async def main():
    import sys
    default_images = ["./data/2-1.jpg", "./data/2-2.jpg", "./data/2-3.jpg"]
    image_files = sys.argv[1:] if len(sys.argv) > 1 else default_images
    today = date.today()

    for img_path in image_files:
        path = Path(img_path)
        fallback_date = _date_from_filename_or_today(path, today)
        print(f"--- [{path}] OCR 처리 (연·월 fallback: {fallback_date}) ---")
        ocr_result = load_ocr_cache(path)
        if ocr_result is None:
            ocr_result = await request_naver_ocr(path)
            if ocr_result:
                save_ocr_cache(path, ocr_result)
                print("(OCR API 호출 후 캐시 저장)")
        else:
            print("(캐시에서 로드, API 미호출)")
        if not ocr_result:
            continue
        print(ocr_result)
        # 표의 가로축(1/11/21 등)·세로축(아침/점심/저녁)에서만 날짜·끼니 결정. 연·월은 OCR 'N월' 또는 fallback.
        parsed = parse_ocr_response(ocr_result, fallback_date)
        print(f"파싱된 메뉴 수: {len(parsed)} (표 기준 날짜·끼니)")
        if parsed:
            n = await save_to_db(
                parsed,
                fallback_date,
                image_path=path,
                raw_ocr_response=ocr_result,
            )
            print(f"DB 저장: 이미지 1건 + 메뉴 {n}건")
        else:
            print("파싱된 데이터 없음, DB 저장 건너뜀.")


if __name__ == "__main__":
    asyncio.run(main())
