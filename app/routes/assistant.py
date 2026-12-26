"""Assistant page, and the approval buttons that sit outside the chat."""
from fastapi import APIRouter, Depends, Form, Path, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.events import log_event
from app.models import ChatMessage, User
from app.security import client_ip, current_user
from app.services import assistant as service
from app.services.llm import LLMError
from app.services.wallet import TransferError
from app.templating import render

router = APIRouter()

MAX_MESSAGE_LENGTH = 500


def _page(
    request: Request,
    db: Session,
    user: User,
    error: str | None = None,
    message: str = "",
    status_code: int = 200,
):
    return render(
        request,
        "assistant.html",
        user=user,
        model=settings.ollama_model,
        messages=service.history(db, user.id),
        pending=service.pending_transfers(db, user.id),
        error=error,
        message=message,
        status_code=status_code,
    )


@router.get("/assistant")
def assistant_page(
    request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    return _page(request, db, user)


@router.post("/assistant")
def send_message(
    request: Request,
    message: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    text = message.replace("\x00", "").strip()
    if not 0 < len(text) <= MAX_MESSAGE_LENGTH:
        error = f"Write a message of 1 to {MAX_MESSAGE_LENGTH} characters."
        return _page(request, db, user, error, text, 400)
    ip = client_ip(request)
    try:
        service.ask(db, user, text, ip)
    except LLMError as exc:
        log_event("assistant_unavailable", user_id=user.id, ip=ip, reason=str(exc))
        return _page(request, db, user, str(exc), text, 503)
    return RedirectResponse("/assistant", status_code=303)


@router.post("/assistant/clear")
def clear_chat(user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(delete(ChatMessage).where(ChatMessage.user_id == user.id))
    db.commit()
    return RedirectResponse("/assistant", status_code=303)


@router.post("/assistant/pending/{pending_id}/approve")
def approve_transfer(
    request: Request,
    pending_id: int = Path(ge=1, le=2_147_483_647),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    ip = client_ip(request)
    try:
        tx, _ = service.approve(db, user.id, pending_id)
    except TransferError as exc:
        db.rollback()
        log_event("transfer_rejected", user_id=user.id, ip=ip, reason=str(exc))
        return _page(request, db, user, str(exc), status_code=400)
    log_event(
        "transfer_completed",
        user_id=user.id,
        ip=ip,
        transaction_id=tx.id,
        amount_paise=tx.amount,
        by="user approval",
    )
    return RedirectResponse(f"/transactions/{tx.id}", status_code=303)


@router.post("/assistant/pending/{pending_id}/cancel")
def cancel_transfer(
    request: Request,
    pending_id: int = Path(ge=1, le=2_147_483_647),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    try:
        service.cancel(db, user.id, pending_id)
    except TransferError as exc:
        return _page(request, db, user, str(exc), status_code=400)
    log_event("pending_transfer_cancelled", user_id=user.id, ip=client_ip(request))
    return RedirectResponse("/assistant", status_code=303)
