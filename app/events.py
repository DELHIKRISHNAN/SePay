"""Security event logging, to the database and to the container log."""
import json
import logging

from app.database import SessionLocal
from app.models import SecurityEvent

logger = logging.getLogger("securepay.security")
logger.setLevel(logging.INFO)
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s SECURITY %(message)s"))
    logger.addHandler(_handler)

SECRET_WORDS = ("password", "token", "cookie", "secret", "hash", "key")


def _redact(details: dict) -> dict:
    return {
        name: "[REDACTED]" if any(w in name.lower() for w in SECRET_WORDS) else value
        for name, value in details.items()
    }


def log_event(
    event: str, *, user_id: int | None = None, ip: str | None = None, **details
) -> None:
    """Save an event in its own transaction, so a rollback cannot erase it."""
    safe = _redact(details)
    with SessionLocal() as db:
        db.add(SecurityEvent(event=event, user_id=user_id, ip=ip, details=safe))
        db.commit()
    # JSON escapes line breaks, so user input cannot forge extra log lines.
    logger.info(
        json.dumps({"event": event, "user_id": user_id, "ip": ip, "details": safe})
    )
