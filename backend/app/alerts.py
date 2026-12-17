"""Alarme in einen Teams-Kanal.

Nach jedem Collector-Durchlauf wird pro Raum zusammengestellt, welche Probleme gerade bestehen:
Geraet offline (z. B. Agent meldet sich nicht), Teams-Rooms-App laeuft nicht, Geraet fehlt
(Kamera, Mikrofon, Lautsprecher, Displays, Touchpanel, AirMedia). Besteht ein Problem laenger als
ALERT_DELAY, geht eine Nachricht an den Kanal; aendert sich die Liste, eine Aktualisierung; sind alle
Probleme weg, eine Entwarnung. Raeume ohne Probleme bleiben stumm.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .models import AlertState, DeviceStatus, utcnow
from .services import location_path, rooms

log = logging.getLogger("alerts")

# Gruende, die keinen Alarm ausloesen (nicht ausgewaehlt: wenig Speicher, ausstehender Neustart)
IGNORED = ("Wenig Speicher",)


def room_problems(room) -> list[str]:
    problems = []
    for d in sorted(room.devices, key=lambda x: x.name.lower()):
        if d.status == DeviceStatus.offline:
            problems.append(f"{d.name}: offline" + (f" ({d.status_reason})" if d.status_reason else ""))
        elif d.status == DeviceStatus.warning:
            for reason in (d.status_reason or "").split("; "):
                if reason and not reason.startswith(IGNORED):
                    problems.append(f"{d.name}: {reason}")
    return problems


def _card(title: str, color: str, room, lines: list[str], since: datetime | None) -> dict:
    body = [
        {"type": "TextBlock", "text": title, "weight": "Bolder", "size": "Medium", "color": color, "wrap": True},
        {"type": "TextBlock", "text": location_path(room) or room.name, "isSubtle": True, "spacing": "None",
         "wrap": True},
    ]
    if lines:
        body.append({"type": "TextBlock", "text": "\n".join(f"- {x}" for x in lines), "wrap": True})
    if since:
        local = since.astimezone()
        body.append({"type": "TextBlock", "text": f"Seit {local:%d.%m.%Y %H:%M}", "isSubtle": True,
                     "size": "Small", "wrap": True})
    card = {"type": "AdaptiveCard", "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "version": "1.2", "body": body}
    if settings.public_url:
        card["actions"] = [{"type": "Action.OpenUrl", "title": "Raum öffnen",
                            "url": f"{settings.public_url}/#/room/{room.id}"}]
    return {"type": "message", "attachments": [
        {"contentType": "application/vnd.microsoft.card.adaptive", "contentUrl": None, "content": card}]}


def send(payload: dict) -> bool:
    try:
        r = httpx.post(settings.teams_webhook_url, json=payload, timeout=15)
        if r.status_code >= 300:
            log.warning("Teams-Webhook antwortet %s: %s", r.status_code, r.text[:200])
            return False
        return True
    except httpx.HTTPError as e:
        log.warning("Teams-Webhook nicht erreichbar: %s", e)
        return False


def evaluate(db: Session, now: datetime | None = None, sender=send) -> int:
    """Prueft alle Raeume und verschickt faellige Nachrichten. Gibt die Zahl der Nachrichten zurueck."""
    if not settings.teams_webhook_url:
        return 0
    now = now or utcnow()
    delay = timedelta(seconds=settings.alert_delay)
    states = {s.room_id: s for s in db.scalars(select(AlertState))}
    sent = 0
    for room in rooms(db):
        current = room_problems(room)
        state = states.pop(room.id, None)
        if current:
            if state is None:
                state = AlertState(room_id=room.id, problems=current, since=now, sent_at=None)
                db.add(state)
            since = state.since if state.since.tzinfo else state.since.replace(tzinfo=timezone.utc)
            if state.sent_at is None:
                state.problems = current
                if now - since >= delay and sender(_card(f"Problem in {room.name}", "Attention", room, current, since)):
                    state.sent_at = now
                    sent += 1
            elif state.problems != current:
                if sender(_card(f"Geändert: {room.name}", "Warning", room, current, since)):
                    state.problems = current
                    state.sent_at = now
                    sent += 1
        elif state is not None:
            if state.sent_at is None or sender(_card(f"Behoben: {room.name}", "Good", room, [], None)):
                if state.sent_at is not None:
                    sent += 1
                db.delete(state)
    for orphan in states.values():   # Raum geloescht
        db.delete(orphan)
    db.commit()
    return sent
