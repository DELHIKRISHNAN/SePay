"""Balance, send money and transaction history."""
import uuid

from fastapi import APIRouter, Depends, Form, HTTPException, Path, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.events import log_event
from app.models import User, Wallet
from app.security import client_ip, current_user
from app.services import wallet as service
from app.templating import render

router = APIRouter()


def _wallet_page(
    request: Request,
    db: Session,
    user: User,
    error: str | None = None,
    form: dict | None = None,
):
    return render(
        request,
        "wallet.html",
        user=user,
        balance=db.get_one(Wallet, user.id, populate_existing=True).balance,
        recent=service.list_transactions(db, user.id, limit=5),
        # A new key for every form. Sending the same form twice reuses the key.
        idempotency_key=str(uuid.uuid4()),
        error=error,
        form=form or {},
        status_code=400 if error else 200,
    )


@router.get("/wallet")
def wallet(
    request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    return _wallet_page(request, db, user)


@router.post("/transfer")
def send_money(
    request: Request,
    recipient: str = Form(""),
    amount: str = Form(""),
    note: str = Form(""),
    idempotency_key: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    ip = client_ip(request)
    try:
        paise = service.parse_amount(amount)
        tx, created = service.transfer(
            db, user.id, recipient, paise, note, idempotency_key
        )
    except service.TransferError as exc:
        log_event("transfer_rejected", user_id=user.id, ip=ip, reason=str(exc))
        form = {"recipient": recipient, "amount": amount, "note": note}
        return _wallet_page(request, db, user, error=str(exc), form=form)

    log_event(
        "transfer_completed" if created else "transfer_replayed",
        user_id=user.id,
        ip=ip,
        transaction_id=tx.id,
        amount_paise=tx.amount,
    )
    return RedirectResponse(f"/transactions/{tx.id}", status_code=303)


@router.get("/transactions")
def history(
    request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    transactions = service.list_transactions(db, user.id)
    return render(request, "transactions.html", user=user, transactions=transactions)


@router.get("/transactions/{transaction_id}")
def transaction_detail(
    request: Request,
    transaction_id: int = Path(ge=1, le=2_147_483_647),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    tx = service.get_transaction(db, transaction_id, user.id)
    if tx is None:
        log_event(
            "transaction_not_found_or_denied",
            user_id=user.id,
            ip=client_ip(request),
            transaction_id=transaction_id,
        )
        # The same answer for "missing" and "not yours" reveals nothing.
        raise HTTPException(status_code=404, detail="Transaction not found")
    return render(request, "transaction_detail.html", user=user, tx=tx)
