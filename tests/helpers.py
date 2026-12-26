import uuid

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import Transaction, User, Wallet


def balance(username: str) -> int:
    with SessionLocal() as db:
        return db.scalar(
            select(Wallet.balance).join(User).where(User.username == username)
        )


def transaction_count() -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(Transaction))


def send(client, recipient="bob", amount="100", note="", key=None):
    return client.post(
        "/transfer",
        data={
            "recipient": recipient,
            "amount": amount,
            "note": note,
            "idempotency_key": key or str(uuid.uuid4()),
        },
    )
