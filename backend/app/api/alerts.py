"""Alarmliste: offene Alarme, Verlauf, Quittieren, Teams-Testnachricht."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user, viewer
from ..config import settings
from ..db import get_db
from ..models import AlertEvent, AlertState, Location, User, utcnow
from ..services import location_path, room_ids_under

router = APIRouter(prefix="/api/alerts", tags=["Alarme"])


@router.get("", dependencies=[Depends(viewer)])
def alerts(location: int | None = None, db: Session = Depends(get_db)):
    ids = room_ids_under(db, location) if location is not None else None
    open_alerts = []
    for s in db.scalars(select(AlertState).where(AlertState.raised_at.is_not(None)).order_by(AlertState.raised_at)):
        room = db.get(Location, s.room_id)
        if room is None or (ids is not None and room.id not in ids):
            continue
        open_alerts.append({"room_id": room.id, "room_name": room.name, "path": location_path(room),
                            "problems": s.problems, "since": s.since, "raised_at": s.raised_at,
                            "ack_at": s.ack_at, "ack_by": s.ack_by})
    history = [{"id": e.id, "ts": e.ts, "room_id": e.room_id, "room_name": e.room_name, "kind": e.kind,
                "problems": e.problems, "user": e.user}
               for e in db.scalars(_history_query(ids))]
    return {"open": open_alerts, "history": history, "teams": bool(settings.teams_webhook_url)}


def _history_query(ids: set[int] | None):
    q = select(AlertEvent).order_by(AlertEvent.id.desc())
    if ids is not None:
        q = q.where(AlertEvent.room_id.in_(ids or {-1}))
    return q.limit(200)


@router.post("/{room_id}/ack")
def ack(room_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    state = db.get(AlertState, room_id)
    if state is None or state.raised_at is None:
        raise HTTPException(404, "Kein offener Alarm fuer diesen Raum")
    if state.ack_at is None:
        state.ack_at, state.ack_by = utcnow(), user.username
        room = db.get(Location, room_id)
        db.add(AlertEvent(room_id=room_id, room_name=room.name if room else "", kind="ack",
                          problems=state.problems, user=user.username))
        db.commit()
    return {"ok": True}


@router.post("/test", dependencies=[Depends(current_user)])
def alerts_test():
    """Schickt eine Testnachricht in den Teams-Kanal."""
    from ..alerts import send
    if not settings.teams_webhook_url:
        raise HTTPException(400, "TEAMS_WEBHOOK_URL ist nicht gesetzt")
    payload = {"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive",
               "contentUrl": None, "content": {"type": "AdaptiveCard", "version": "1.2", "body": [
                   {"type": "TextBlock", "text": "Testnachricht vom Crestron-Monitoring", "weight": "Bolder", "wrap": True},
                   {"type": "TextBlock", "text": "Wenn du das liest, kommen Alarme in diesem Kanal an.", "wrap": True}]}}]}
    if not send(payload):
        raise HTTPException(502, "Teams hat die Nachricht nicht angenommen, Details im Server-Log (docker compose logs app)")
    return {"ok": True}
