"""Raumuebersicht und Auswertungen."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..config import settings
from ..db import get_db
from ..models import Device, DeviceEvent, DeviceStatus, DeviceKind
from ..schemas import RoomCell, RoomOverview
from ..services import location_path, rooms, worst_status

router = APIRouter(prefix="/api", tags=["Uebersicht"], dependencies=[Depends(current_user)])


TOUCH_MODELS = ("TS-", "TSW-", "CCS-UC")
MTR_HW = {"camera": "Camera", "microphone": "Conference Microphone", "speaker": "Conference Speaker"}
HW_LABELS = {"camera": "Kamera", "microphone": "Mikrofon", "speaker": "Lautsprecher"}


def _device_cell(devs: list[Device]) -> RoomCell:
    if not devs:
        return RoomCell()
    worst = worst_status(devs)
    d = next(x for x in devs if x.status == worst)
    text = d.status_reason or ", ".join(x.model or x.name for x in devs)
    return RoomCell(state=worst.value, text=text, device_id=d.id)


def _hw_cell(pc: Device | None, key: str) -> RoomCell:
    if pc is None:
        return RoomCell()
    det = pc.details or {}
    hw = det.get("mtr_hardware") or {}
    value = (hw.get(MTR_HW[key]) or "").lower()
    if value == "healthy":
        return RoomCell(state="online", text=f"{HW_LABELS[key]} ok", device_id=pc.id)
    if value == "unhealthy":
        return RoomCell(state="warning", text=f"{HW_LABELS[key]} nicht verfügbar", device_id=pc.id)
    found = det.get({"camera": "cameras", "microphone": "microphones", "speaker": "speakers"}[key])
    if found:
        return RoomCell(state="online", text=", ".join(found), device_id=pc.id)
    if found == []:
        return RoomCell(state="warning", text=f"{HW_LABELS[key]} nicht verfügbar", device_id=pc.id)
    return RoomCell(state="unknown", text="Keine Angabe vom Agent", device_id=pc.id)


def _display_cell(pc: Device | None) -> RoomCell:
    if pc is None:
        return RoomCell()
    det = pc.details or {}
    shown = [d for d in (det.get("displays") or []) if d.get("active") is not False]
    expected = det.get("expected_displays")
    if not expected:
        return RoomCell(state="online" if shown else "none", text=f"{len(shown)} erkannt", device_id=pc.id)
    state = "online" if len(shown) >= expected else "warning"
    return RoomCell(state=state, text=f"{len(shown)} von {expected} erkannt", device_id=pc.id)


# Gruende, die eine eigene Spalte haben und deshalb den PC-Punkt nicht gelb machen
_OWN_COLUMN = ("Kamera ", "Mikrofon ", "Lautsprecher ", "Nur ")


def _pc_cell(pcs: list[Device]) -> RoomCell:
    if not pcs:
        return RoomCell()
    pc = pcs[0]
    if pc.status in (DeviceStatus.offline, DeviceStatus.unknown):
        return RoomCell(state=pc.status.value, text=pc.status_reason or "Keine Meldung", device_id=pc.id)
    own = [r for r in (pc.status_reason or "").split("; ") if r and not r.startswith(_OWN_COLUMN)]
    if own:
        return RoomCell(state="warning", text="; ".join(own), device_id=pc.id)
    det = pc.details or {}
    text = "Teams Rooms läuft" if det.get("mtr_app_running") else "ok"
    return RoomCell(state="online", text=text, device_id=pc.id)


@router.get("/overview", response_model=list[RoomOverview])
def overview(db: Session = Depends(get_db)):
    result = []
    for room in rooms(db):
        devs = list(room.devices)
        pcs = [d for d in devs if d.kind == DeviceKind.mtr_pc]
        pc = next((d for d in pcs if (d.details or {}).get("uptime_seconds") is not None), pcs[0] if pcs else None)
        pcd = (pc.details or {}) if pc else {}
        cres = [d for d in devs if d.kind == DeviceKind.cresnext]
        touch = [d for d in cres if (d.model or "").upper().startswith(TOUCH_MODELS)]
        airmedia = [d for d in cres if (d.model or "").upper().startswith("AM-") and d not in touch]
        status = worst_status(devs)
        reasons = [f"{d.name}: {d.status_reason}" for d in devs if d.status != DeviceStatus.online and d.status_reason]
        cells = {
            "pc": _pc_cell([pc] if pc else []),
            "touchpanel": _device_cell(touch),
            "airmedia": _device_cell(airmedia),
            "camera": _hw_cell(pc, "camera"),
            "microphone": _hw_cell(pc, "microphone"),
            "speaker": _hw_cell(pc, "speaker"),
            "displays": _display_cell(pc),
        }
        result.append(RoomOverview(
            id=room.id, name=room.name, path=location_path(room), status=status,
            device_count=len(devs),
            offline_count=sum(1 for d in devs if d.status == DeviceStatus.offline),
            in_meeting=any((d.details or {}).get("in_meeting") for d in devs),
            pc_uptime_seconds=pcd.get("uptime_seconds"),
            pc_disk_free_gb=pcd.get("disk_free_gb"),
            status_reason="; ".join(reasons),
            cells=cells,
        ))
    return result


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _intervals(events: list[DeviceEvent], start: datetime, end: datetime, initial: str, on_values: set[str]):
    """Summiert die Zeit, in der der Wert in on_values lag. Ereignisse muessen nach Zeit sortiert sein."""
    total = 0.0
    state, since = initial, start
    for e in events:
        ts = _aware(e.ts)
        if ts < start:
            state = e.value
            continue
        if state in on_values:
            total += (ts - since).total_seconds()
        state, since = e.value, ts
    if state in on_values:
        total += (end - since).total_seconds()
    return total


@router.get("/analytics")
def analytics(days: int = 7, db: Session = Depends(get_db)):
    """Verfuegbarkeit und Meetingzeit je Raum im gewaehlten Zeitraum."""
    days = max(1, min(days, 365))
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    out = []
    for room in rooms(db):
        devs = [d for d in room.devices if d.kind.value != "manual"]
        availability = []
        meeting_seconds = 0.0
        for d in devs:
            evs = list(db.scalars(select(DeviceEvent).where(DeviceEvent.device_id == d.id)
                                  .order_by(DeviceEvent.ts)))
            status_evs = [e for e in evs if e.type == "status"]
            created = max(_aware(d.created_at), start)
            if created < end and status_evs:
                up = _intervals(status_evs, created, end, "unknown", {"online", "warning"})
                availability.append(up / (end - created).total_seconds())
            usage = [e for e in evs if e.type == "usage" and e.key == "in_meeting"]
            meeting_seconds += _intervals(usage, start, end, "off", {"on"})
        out.append({
            "room_id": room.id, "room": room.name, "path": location_path(room),
            "availability_percent": round(100 * sum(availability) / len(availability), 1) if availability else None,
            "meeting_hours": round(meeting_seconds / 3600, 1),
        })
    return {"days": days, "rooms": out}


@router.get("/inventory")
def inventory(db: Session = Depends(get_db)):
    rows = []
    for d in db.scalars(select(Device).order_by(Device.name)):
        rows.append({"id": d.id, "name": d.name, "kind": d.kind.value, "room": d.room.name if d.room else "",
                     "path": location_path(d.room) if d.room else "", "model": d.model, "serial": d.serial,
                     "mac": d.mac, "firmware": d.firmware, "hostname": d.hostname, "ip": d.ip})
        for p in (d.details or {}).get("peripherals", []) or []:
            rows.append({"id": None, "name": p.get("name", ""), "kind": "usb", "room": d.room.name if d.room else "",
                         "path": location_path(d.room) if d.room else "", "model": p.get("name", ""),
                         "serial": "", "mac": "", "firmware": "", "hostname": f"an {d.name}", "ip": ""})
        for disp in (d.details or {}).get("displays", []) or []:
            rows.append({"id": None, "name": f"Display {disp.get('manufacturer', '')}".strip(), "kind": "display",
                         "room": d.room.name if d.room else "", "path": location_path(d.room) if d.room else "",
                         "model": disp.get("model", ""), "serial": disp.get("serial", ""), "mac": "",
                         "firmware": "", "hostname": f"an {d.name}", "ip": ""})
    return rows


@router.post("/alerts/test")
def alerts_test(db: Session = Depends(get_db)):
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
