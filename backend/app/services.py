"""Gemeinsame Logik fuer Collector, Agent-Empfang und API."""
from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import STATUS_RANK, Device, DeviceEvent, DeviceKind, DeviceStatus, Location, LocationKind, utcnow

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


def set_usage(db: Session, device: Device, key: str, active: bool, ts=None) -> None:
    """Speichert Nutzungswechsel (z. B. Meeting beginnt/endet) als Ereignis, optional mit Zeitpunkt."""
    details = dict(device.details or {})
    previous = details.get(key)
    if previous != active:
        event = DeviceEvent(device_id=device.id, type="usage", key=key, value="on" if active else "off")
        if ts is not None:
            event.ts = ts
        db.add(event)
    details[key] = active
    device.details = details


def normalize_mac(mac: str) -> str:
    """'00:10:7F:AB:CD:EF', '00-10-7f-ab-cd-ef', '00107fabcdef' -> '00:10:7f:ab:cd:ef'."""
    hexdigits = "".join(c for c in (mac or "").lower() if c in "0123456789abcdef")
    if len(hexdigits) != 12:
        return ""
    return ":".join(hexdigits[i:i + 2] for i in range(0, 12, 2))


def _find_crestron_device(db: Session, mac: str, serial: str, hostname: str, room_id: int | None) -> Device | None:
    candidates = list(db.scalars(select(Device).where(Device.kind == DeviceKind.cresnext)))
    if mac:
        for d in candidates:
            if normalize_mac(d.mac) == mac:
                return d
    if serial:
        for d in candidates:
            if d.serial and d.serial == serial:
                return d
    if hostname:
        for d in candidates:
            if d.room_id in (room_id, None) and d.hostname and d.hostname.lower() == hostname.lower():
                return d
    return None


# Crestron-PCs (CCC, UC-Engine) antworten ebenfalls auf die Autodiscovery. Sie melden sich ueber
# ihren eigenen Agent und gehoeren nicht als CresNext-Geraet in die Liste.
_PC_MODEL = re.compile(r"^(CCC-|UC-ENGINE|UC-C\d|UC-B\d|UC-M\d)", re.IGNORECASE)


def _is_crestron_pc(db: Session, item) -> bool:
    if _PC_MODEL.match((item.model or "").strip()) or _PC_MODEL.match((item.discovery or "").strip()):
        return True
    host = (item.hostname or "").strip().lower()
    if not host:
        return False
    pcs = db.scalars(select(Device.hostname).where(Device.kind == DeviceKind.mtr_pc))
    return any(h and h.lower() == host for h in pcs)


def room_crestron_macs(db: Session, room_id: int | None) -> list[str]:
    """MAC-Adressen der Crestron-Geraete eines Raums; nur diese fragt der Agent per API ab."""
    if room_id is None:
        return []
    devices = db.scalars(select(Device).where(Device.kind == DeviceKind.cresnext, Device.room_id == room_id))
    return sorted({m for m in (normalize_mac(d.mac) for d in devices) if m})


def apply_agent_crestron(db: Session, pc: Device, items: list) -> None:
    """Uebernimmt die Crestron-Geraete, die der Agent eines Teams-Rooms-PCs in seinem Netz gefunden hat.

    Geraete werden ueber MAC-Adresse, Seriennummer oder Hostnamen wiedererkannt; die IP-Adresse wird
    nur mitgeschrieben, weil sie sich aendern kann. Liegen mehrere Raeume im selben Subnetz, findet
    ein Agent auch die Geraete der Nachbarraeume. Deshalb gilt:
    - Geraete im Raum des PCs: Inventar und Status werden uebernommen.
    - Neue Geraete mit Verbindung zum PC (paired): werden dem Raum des PCs zugeordnet.
    - Andere neue Geraete: werden ohne Raum angelegt und einmalig von Hand zugeordnet.
    - Geraete anderer Raeume: nur die IP-Adresse wird aktualisiert.
    - Geraete des Raums, die der Agent nicht mehr findet, gelten als offline.
    """
    now = utcnow().isoformat()
    cutoff = (utcnow() - timedelta(days=7)).isoformat()
    seen: set[int] = set()
    for item in items:
        if _is_crestron_pc(db, item):
            continue
        mac = normalize_mac(item.mac)
        device = _find_crestron_device(db, mac, item.serial.strip(), item.hostname.strip(), pc.room_id)
        if device is None:
            device = Device(name=(item.hostname or item.model or item.ip or "Crestron-Geraet")[:128],
                            kind=DeviceKind.cresnext, room_id=pc.room_id if item.paired else None,
                            details={})
            db.add(device)
            db.flush()
        elif device.room_id is None and item.paired and pc.room_id is not None:
            device.room_id = pc.room_id
        if device.id in seen:
            continue
        seen.add(device.id)
        if item.ip:
            device.ip = item.ip[:64]

        details = dict(device.details or {})
        details["discovery"] = item.discovery
        if device.room_id is None:
            # gefunden, aber noch keinem Raum zugeordnet
            details["agent_report_at"] = now
            details.pop("agent_pc_id", None)
            # Welche Teams-Rooms-PCs das Geraet sehen: daraus schlaegt die Raumseite die Zuordnung vor
            seen_by = {k: v for k, v in (details.get("seen_by") or {}).items() if v >= cutoff}
            seen_by[str(pc.id)] = now
            details["seen_by"] = seen_by
            device.details = details
            update_inventory(db, device, {"mac": mac, "hostname": item.hostname, "model": item.model,
                                          "firmware": item.firmware})
            set_status(db, device, DeviceStatus.unknown,
                       "Im Netz gefunden, noch keinem Raum zugeordnet")
            continue
        if device.room_id != pc.room_id:
            device.details = details
            continue  # gehoert zu einem anderen Raum; dessen Agent meldet den Zustand

        details.update({"agent_pc_id": pc.id, "agent_report_at": now})
        device.details = details
        update_inventory(db, device, {"model": item.model, "serial": item.serial, "mac": mac,
                                      "firmware": item.firmware, "hostname": item.hostname})
        if item.api_ok:
            set_status(db, device, DeviceStatus.online, "")
        elif item.api_ok is False:
            set_status(db, device, DeviceStatus.warning,
                       f"Im Raum gefunden, aber API-Abfrage fehlgeschlagen: {item.api_error}")
        else:
            set_status(db, device, DeviceStatus.warning,
                       "Im Raum gefunden; keine Crestron-Zugangsdaten auf dem Server hinterlegt")

    if pc.room_id is not None:
        missing = db.scalars(select(Device).where(Device.kind == DeviceKind.cresnext,
                                                  Device.room_id == pc.room_id))
        for device in missing:
            if device.id in seen or not (device.details or {}).get("agent_report_at"):
                continue  # gefunden, oder von Hand angelegt und vom Server abgefragt
            details = dict(device.details or {})
            details.update({"agent_pc_id": pc.id, "agent_report_at": now})
            device.details = details
            set_status(db, device, DeviceStatus.offline, "Vom Agent im Raum nicht gefunden")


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


def rooms(db: Session, under: int | None = None) -> list[Location]:
    """Alle Raeume, mit under nur die unterhalb dieses Standorts/Gebaeudes/dieser Etage (oder der Raum selbst)."""
    all_rooms = list(db.scalars(select(Location).where(Location.kind == LocationKind.room).order_by(Location.name)))
    if under is None:
        return all_rooms
    ids = room_ids_under(db, under)
    return [r for r in all_rooms if r.id in ids]


def room_ids_under(db: Session, location_id: int) -> set[int]:
    locs = list(db.scalars(select(Location)))
    children: dict[int | None, list[Location]] = {}
    for loc in locs:
        children.setdefault(loc.parent_id, []).append(loc)
    start = next((loc for loc in locs if loc.id == location_id), None)
    if start is None:
        return set()
    out, stack = set(), [start]
    while stack:
        node = stack.pop()
        if node.kind == LocationKind.room:
            out.add(node.id)
        stack.extend(children.get(node.id, []))
    return out


def scopes(db: Session) -> list[dict]:
    """Standorte, Gebaeude und Etagen, unter denen Raeume liegen: zur Auswahl in Webinterface und Wandanzeige."""
    out = []
    for loc in db.scalars(select(Location).where(Location.kind != LocationKind.room)):
        n = len(room_ids_under(db, loc.id))
        if n:
            path = location_path(loc)
            out.append({"id": loc.id, "name": loc.name, "kind": loc.kind.value, "path": path,
                        "label": f"{path} / {loc.name}" if path else loc.name, "rooms": n,
                        "depth": path.count(" / ") + 1 if path else 0})
    out.sort(key=lambda s: s["label"].lower())
    return out
