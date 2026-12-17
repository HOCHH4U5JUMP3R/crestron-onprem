import hmac

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import User
from .security import hash_password


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    user_id = request.session.get("user_id")
    user = db.get(User, user_id) if user_id else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Nicht angemeldet")
    return user


def viewer(request: Request, db: Session = Depends(get_db)) -> User | None:
    """Angemeldeter Benutzer oder die Wandanzeige mit KIOSK_KEY (nur lesend, nur fuer GET)."""
    key = request.headers.get("x-kiosk-key", "")
    if key and settings.kiosk_key and request.method == "GET" and hmac.compare_digest(key, settings.kiosk_key):
        return None
    return current_user(request, db)


def ensure_admin(db: Session) -> None:
    """Legt beim ersten Start einen Administrator aus ADMIN_USERNAME/ADMIN_PASSWORD an."""
    if db.scalar(select(User).limit(1)) is not None:
        return
    if not settings.admin_password:
        raise RuntimeError("Es gibt noch keinen Benutzer. Bitte ADMIN_PASSWORD fuer den ersten Start setzen.")
    db.add(User(username=settings.admin_username, password_hash=hash_password(settings.admin_password)))
    db.commit()
