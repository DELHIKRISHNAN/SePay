"""Admin page: users and recent security events."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import SecurityEvent, User
from app.security import admin_user
from app.templating import render

router = APIRouter()


@router.get("/admin")
def admin_page(
    request: Request, user: User = Depends(admin_user), db: Session = Depends(get_db)
):
    users = db.scalars(select(User).order_by(User.id).limit(200)).all()
    events = db.scalars(
        select(SecurityEvent).order_by(SecurityEvent.id.desc()).limit(50)
    ).all()
    return render(request, "admin.html", user=user, users=users, events=events)
