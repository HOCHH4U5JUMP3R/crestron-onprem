"""Raumuebersicht und Auswertungen."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..db import get_db
from ..models import Device, DeviceEvent, DeviceStatus, DeviceKind
from ..schemas import RoomOverview
from ..services import location_path, rooms, worst_status

router = APIRouter(prefix="/api", tags=["Uebersicht"], dependencies=[Depends(current_user)])


@router.get("/overview", response_model=list[RoomOverview])
def overview(db: Session = Depends(get_db)):
    result = []
    for room in rooms(db):
        devs = list(room.devices)
        pc = next((d for d in devs if d.kind == DeviceKind.mtr_pc and (d.details or {}).get("uptime_seconds") is not None), None)
        pcd = (pc.details or {}) if pc else {}
        result.append(RoomOverview(
            id=room.id, name=room.name, path=location_path(room), status=worst_status(devs),
            device_count=len(devs),
            offline_count=sum(1 for d in devs if d.status == DeviceStatus.offline),
            in_meeting=any((d.details or {}).get("in_meeting") for d in devs),
            pc_uptime_seconds=pcd.get("uptime_seconds"),
            pc_disk_free_gb=pcd.get("disk_free_gb"),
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
