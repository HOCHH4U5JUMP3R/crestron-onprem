"""Gemeinsame Logik fuer Collector, Agent-Empfang und API."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import STATUS_RANK, Device, DeviceEvent, DeviceStatus, Location, LocationKind, utcnow

INVENTORY_FIELDS = ("model", "serial", "mac", "firmware", "hostname")


def set_status(db: Session, device: Device, status: DeviceStatus, reason: str = "") -> None:
    now = utcnow()
    if device.status != status:
        db.add(DeviceEvent(device_id=device.id, ts=now, type="status", key="status", value=status.value,
                           data={"previous": device.status.value if device.status else None, "reason": reason}))
    device.status = status
    device.status_reason = reason[:255]
    device.last_check = now
    if status in (DeviceStatus.online, DeviceStatus.warning):
        device.last_seen = now


def update_inventory(db: Session, device: Device, values: dict) -> None:
    """Uebernimmt gefundene Inventardaten und protokolliert Aenderungen (z. B. neue Firmware)."""
    for field in INVENTORY_FIELDS:
        new = (values.get(field) or "").strip()
        if not new:
            continue
        old = getattr(device, field) or ""
        if new != old:
            if old:
                db.add(DeviceEvent(device_id=device.id, type="inventory", key=field, value=new[:255],
                                   data={"previous": old}))
            setattr(device, field, new[:128])


def set_usage(db: Session, device: Device, key: str, active: bool) -> None:
    """Speichert Nutzungswechsel (z. B. Meeting beginnt/endet) als Ereignis."""
    details = dict(device.details or {})
    previous = details.get(key)
    if previous != active:
        db.add(DeviceEvent(device_id=device.id, type="usage", key=key, value="on" if active else "off"))
    details[key] = active
    device.details = details


def location_path(loc: Location) -> str:
    parts = []
    node = loc.parent
    while node is not None:
        parts.append(node.name)
        node = node.parent
    return " / ".join(reversed(parts))


def worst_status(devices: list[Device]) -> DeviceStatus:
    monitored = [d for d in devices if d.kind.value != "manual"]
    if not monitored:
        return DeviceStatus.unknown
    return max((d.status for d in monitored), key=lambda s: STATUS_RANK[s])


def rooms(db: Session) -> list[Location]:
    return list(db.scalars(select(Location).where(Location.kind == LocationKind.room).order_by(Location.name)))
