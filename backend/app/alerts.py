"""Alarme: Alarmliste im Webinterface, optional zusaetzlich in einen Teams-Kanal.

Nach jedem Collector-Durchlauf wird pro Raum zusammengestellt, welche Probleme gerade bestehen:
Geraet offline (z. B. Agent meldet sich nicht), Teams-Rooms-App laeuft nicht, Geraet fehlt
(Kamera, Mikrofon, Lautsprecher, Displays, Touchpanel, AirMedia). Besteht ein Problem laenger als
ALERT_DELAY, wird ein Alarm ausgeloest; aendert sich die Liste, eine Aktualisierung; sind alle
Probleme weg, eine Entwarnung. Alles landet im Verlauf (alert_events). Ist TEAMS_WEBHOOK_URL gesetzt,
geht dieselbe Meldung als Karte in den Kanal.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .models import AlertEvent, AlertState, DeviceStatus, utcnow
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


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def evaluate(db: Session, now: datetime | None = None, sender=send) -> int:
    """Prueft alle Raeume, fuehrt Alarmliste und Verlauf und verschickt faellige Teams-Nachrichten.

    Gibt die Zahl der neuen Ereignisse (ausgeloest, geaendert, behoben) zurueck.
    """
    now = now or utcnow()
    delay = timedelta(seconds=settings.alert_delay)
    webhook = bool(settings.teams_webhook_url)
    states = {s.room_id: s for s in db.scalars(select(AlertState))}
    events = 0
    for room in rooms(db):
        current = room_problems(room)
        state = states.pop(room.id, None)
        if current:
            if state is None:
                state = AlertState(room_id=room.id, problems=current, since=now, ack_by="", notify_pending=False)
                db.add(state)
            title = f"Problem in {room.name}"
            if state.raised_at is None:
                state.problems = current
                if now - _aware(state.since) >= delay:
                    state.raised_at = now
                    state.notify_pending = webhook
                    db.add(AlertEvent(ts=now, room_id=room.id, room_name=room.name, kind="raised", problems=current))
                    events += 1
            elif state.problems != current:
                state.problems = current
                state.ack_at, state.ack_by = None, ""     # neues Problem: wieder unquittiert
                state.notify_pending = webhook
                title = f"Geändert: {room.name}"
                db.add(AlertEvent(ts=now, room_id=room.id, room_name=room.name, kind="changed", problems=current))
                events += 1
            if state.notify_pending and webhook:
                if sender(_card(title, "Attention", room, state.problems, _aware(state.since))):
                    state.notify_pending = False
        elif state is not None:
            if state.raised_at is not None:
                db.add(AlertEvent(ts=now, room_id=room.id, room_name=room.name, kind="resolved", problems=[]))
                events += 1
                if webhook:
                    sender(_card(f"Behoben: {room.name}", "Good", room, [], None))
            db.delete(state)
    for orphan in states.values():   # Raum geloescht
        db.delete(orphan)
    db.commit()
    return events
