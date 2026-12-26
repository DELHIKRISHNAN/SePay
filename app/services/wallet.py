"""Wallet rules: reading transactions and moving fake money."""
import re
from decimal import Decimal, InvalidOperation

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.models import Transaction, User, Wallet

MAX_TRANSFER = 100_000_00  # paise, so 1,00,000 rupees
MAX_NOTE_LENGTH = 200
_AMOUNT = re.compile(r"[0-9]{1,7}(\.[0-9]{1,2})?")
_IDEMPOTENCY_KEY = re.compile(r"[A-Za-z0-9-]{16,64}")


class TransferError(Exception):
    """A transfer was refused. The message is safe to show to the user."""


def parse_amount(text: str) -> int:
    """Turn text such as "12.50" into paise."""
    text = text.strip()
    if settings.is_secure:
        # FIX 4: accept plain positive numbers only, within a limit.
        if not _AMOUNT.fullmatch(text):
            raise TransferError("Enter a positive amount with at most 2 decimals.")
        paise = int(Decimal(text) * 100)
        if not 0 < paise <= MAX_TRANSFER:
            raise TransferError("Amount must be between 0.01 and 100000.")
        return paise

    # VULNERABLE 4: any number is accepted, including negative ones. Sending
    # -500 takes 500 from the other person.
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise TransferError("Enter a number.") from None
    # Only stops values that are too large for the database column.
    if not value.is_finite() or abs(value) > 1_000_000_000:
        raise TransferError("Enter a number.")
    return int(value * 100)


def check_details(
    db: Session, sender_id: int, recipient_username: str, note: str
) -> tuple[User, str]:
    """Checks shared by normal transfers and assistant requests."""
    recipient = db.scalar(
        select(User).where(User.username == recipient_username.replace("\x00", "").strip().lower())
    )
    if recipient is None:
        raise TransferError("Recipient not found.")
    if recipient.id == sender_id:
        raise TransferError("You cannot send money to yourself.")
    note = note.strip()
    if len(note) > MAX_NOTE_LENGTH or "\x00" in note:
        raise TransferError(f"Note must be at most {MAX_NOTE_LENGTH} characters.")
    return recipient, note


def transfer(
    db: Session,
    sender_id: int,
    recipient_username: str,
    amount: int,
    note: str,
    idempotency_key: str,
) -> tuple[Transaction, bool]:
    """Send money. Returns the transaction and whether it is a new one."""
    recipient, note = check_details(db, sender_id, recipient_username, note)
    if settings.is_secure:
        return _transfer_secure(
            db, sender_id, recipient.id, amount, note, idempotency_key
        )
    return _transfer_vulnerable(db, sender_id, recipient.id, amount, note), True


def _transfer_vulnerable(
    db: Session, sender_id: int, recipient_id: int, amount: int, note: str
) -> Transaction:
    # VULNERABLE 5: the idempotency key is ignored, rows are not locked, and
    # each step is committed separately. A repeated request pays twice,
    # simultaneous requests can overspend, and a crash halfway loses money.
    sender = db.get_one(Wallet, sender_id)
    if sender.balance < amount:
        raise TransferError("Not enough balance.")
    sender.balance = sender.balance - amount
    db.commit()

    recipient = db.get_one(Wallet, recipient_id)
    recipient.balance = recipient.balance + amount
    db.commit()

    tx = Transaction(
        sender_id=sender_id, recipient_id=recipient_id, amount=amount, note=note
    )
    db.add(tx)
    db.commit()
    return tx


def _transfer_secure(
    db: Session,
    sender_id: int,
    recipient_id: int,
    amount: int,
    note: str,
    idempotency_key: str,
) -> tuple[Transaction, bool]:
    # FIX 5: one database transaction, locked rows, and an idempotency key.
    if amount <= 0:
        raise TransferError("Amount must be positive.")
    if not _IDEMPOTENCY_KEY.fullmatch(idempotency_key):
        raise TransferError("Missing or invalid idempotency key. Reload the page.")

    # Lock both wallets in id order. A fixed order prevents deadlocks when two
    # people pay each other at the same moment.
    wallets = {
        w.user_id: w
        for w in db.scalars(
            select(Wallet)
            .where(Wallet.user_id.in_([sender_id, recipient_id]))
            .order_by(Wallet.user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }

    # The sender's wallet is locked, so no other request can add this key now.
    previous = db.scalar(
        select(Transaction).where(
            Transaction.sender_id == sender_id,
            Transaction.idempotency_key == idempotency_key,
        )
    )
    if previous is not None:
        db.rollback()  # releases the locks
        same = (previous.recipient_id, previous.amount, previous.note) == (
            recipient_id,
            amount,
            note,
        )
        if not same:
            raise TransferError("This form was already used. Reload the page.")
        return previous, False

    if wallets[sender_id].balance < amount:
        db.rollback()
        raise TransferError("Not enough balance.")

    wallets[sender_id].balance -= amount
    wallets[recipient_id].balance += amount
    tx = Transaction(
        sender_id=sender_id,
        recipient_id=recipient_id,
        amount=amount,
        note=note,
        idempotency_key=idempotency_key,
    )
    db.add(tx)
    db.commit()  # everything is saved together, or nothing is
    return tx, True


def _with_names(query):
    return query.options(
        joinedload(Transaction.sender), joinedload(Transaction.recipient)
    )


def list_transactions(db: Session, user_id: int, limit: int = 100) -> list[Transaction]:
    query = (
        select(Transaction)
        .where(or_(Transaction.sender_id == user_id, Transaction.recipient_id == user_id))
        .order_by(Transaction.id.desc())
        .limit(limit)
    )
    return list(db.scalars(_with_names(query)))


def get_transaction(db: Session, transaction_id: int, user_id: int) -> Transaction | None:
    query = select(Transaction).where(Transaction.id == transaction_id)
    if settings.is_secure:
        # FIX 1: only return the row if this user sent or received it.
        query = query.where(
            or_(Transaction.sender_id == user_id, Transaction.recipient_id == user_id)
        )
    # VULNERABLE 1: without that check, changing the number in the URL shows
    # another user's transaction (IDOR).
    return db.scalar(_with_names(query))
