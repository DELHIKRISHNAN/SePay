"""Application entry point."""
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import settings
from app.database import Base, SessionLocal, engine, get_db
from app.routes import admin, assistant, auth, wallet
from app.seed import seed


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed(db)
    if not settings.is_secure:
        logging.getLogger("uvicorn.error").warning(
            "APP_MODE=vulnerable: intentional flaws are ON. Local testing only."
        )
    yield


app = FastAPI(
    title="SecurePay AI Lab",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


@app.middleware("http")
async def browser_protection(request: Request, call_next):
    # Part of FIX 3. SameSite treats every localhost port as the same site, so
    # a page on another local port could still post here. This check stops it.
    origin = request.headers.get("origin")
    if (
        settings.is_secure
        and request.method == "POST"
        and origin is not None
        and urlsplit(origin).netloc != request.headers.get("host")
    ):
        return PlainTextResponse("Cross-origin request blocked", status_code=403)

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    if not request.url.path.startswith("/static"):
        response.headers["Cache-Control"] = "no-store"
    return response


# Refuses other host names, so a website cannot reach this app through DNS tricks.
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)

app.mount(
    "/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static"
)
app.include_router(auth.router)
app.include_router(wallet.router)
app.include_router(assistant.router)
app.include_router(admin.router)


@app.get("/")
def home():
    return RedirectResponse("/wallet", status_code=303)


@app.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "mode": settings.app_mode, "model": settings.ollama_model}
