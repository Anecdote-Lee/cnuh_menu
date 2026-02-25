from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi import Request

from app.routers import menus


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(title="충남대병원 식단", lifespan=lifespan)
app.include_router(menus.router)

BASE_DIR = Path(__file__).resolve().parent
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


@app.get("/")
async def index(request: Request):
    """모바일 친화 식단 메인 페이지."""
    return templates.TemplateResponse("index.html", {"request": request})
