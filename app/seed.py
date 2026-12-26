"""Fake users and fake money.

The app adds this data when the database is empty. To wipe everything and
start again: python -m app.seed --reset
"""
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import Base, SessionLocal, engine
from app.models import Transaction, User, Wallet
from app.security import hash_password

# Public demo passwords. Bob's is weak on purpose, for the brute-force test.
DEMO_USERS = [
    ("admin", "admin-demo-pass-1", "admin", 0),
    ("alice", "alice-demo-pass-1", "user", 5_000_00),
    ("bob", "Welcome123", "user", 3_000_00),
    ("carol", "carol-demo-pass-1", "user", 8_000_00),
]
DEMO_TRANSACTIONS = [
    ("alice", "bob", 250_00, "Lunch"),
    ("bob", "carol", 1_200_00, "Rent share"),
    ("carol", "alice", 75_50, "Movie ticket"),
]


def seed(db: Session) -> bool:
    """Add the demo data if there are no users yet."""
    if db.scalar(select(User.id).limit(1)) is not None:
        return False
    users = {}
    for username, password, role, balance in DEMO_USERS:
        user = User(username=username, password_hash=hash_password(password), role=role)
        user.wallet = Wallet(balance=balance)
        db.add(user)
        db.flush()  # keeps ids in the order listed above
        users[username] = user
    # These are past transactions. The balances above already include them.
    for sender, recipient, amount, note in DEMO_TRANSACTIONS:
        db.add(
            Transaction(
                sender=users[sender],
                recipient=users[recipient],
                amount=amount,
                note=note,
            )
        )
        db.flush()
    db.commit()
    return True


def main() -> None:
    if "--reset" in sys.argv[1:]:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        print("Demo data added." if seed(db) else "Data already exists. Nothing changed.")


if __name__ == "__main__":
    main()
