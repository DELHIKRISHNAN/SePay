"""Shared Jinja2 setup. Jinja2 escapes HTML in .html templates by default."""
from pathlib import Path

from fastapi import Request, Response
from fastapi.templating import Jinja2Templates

from app.config import settings

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


def money(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    return f"{sign}₹{abs(paise) // 100:,}.{abs(paise) % 100:02d}"


templates.env.filters["money"] = money


def render(request: Request, name: str, *, status_code: int = 200, **context) -> Response:
    context.setdefault("user", None)
    context["app_mode"] = settings.app_mode
    return templates.TemplateResponse(request, name, context, status_code=status_code)
