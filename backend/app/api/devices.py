import asyncio
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..db import get_db
from ..models import Device, DeviceEvent, DeviceKind, DeviceStatus, Location, LocationKind, utcnow
from ..schemas import DeviceIn, DeviceOut, EventOut
from ..services import location_path, set_status
from ..security import encrypt, hash_token, new_agent_token


class FoundDeviceOut(BaseModel):
    device: DeviceOut
    last_seen: str
    other_rooms: list[str]


class AssignIn(BaseModel):
    room_id: int


router = APIRouter(prefix="/api/devices", tags=["Geraete"], dependencies=[Depends(current_user)])


def to_out(d: Device) -> DeviceOut:
    out = DeviceOut.model_validate(d)
    out.has_password = bool(d.password_enc)
    out.has_agent_token = bool(d.agent_token_hash)
    return out


def _apply(db: Session, d: Device, body: DeviceIn) -> None:
    if body.room_id is not None:
        room = db.get(Location, body.room_id)
        if room is None or room.kind != LocationKind.room:
            raise HTTPException(400, "Geraete koennen nur einem Raum zugewiesen werden")
    data = body.model_dump(exclude={"password"})
    for k, v in data.items():
        setattr(d, k, v)
    if body.password is not None and body.password != "":
        d.password_enc = encrypt(body.password)


@router.get("", response_model=list[DeviceOut])
def list_devices(room_id: int | None = None, db: Session = Depends(get_db)):
    q = select(Device).order_by(Device.name)
    if room_id is not None:
        q = q.where(Device.room_id == room_id)
    return [to_out(d) for d in db.scalars(q)]


@router.post("", response_model=DeviceOut, status_code=201)
def create_device(body: DeviceIn, db: Session = Depends(get_db)):
    d = Device(name=body.name, kind=body.kind, details={})
    _apply(db, d, body)
    db.add(d)
    db.commit()
    return to_out(d)


def _room_label(room: Location) -> str:
    path = location_path(room)
    return f"{path} / {room.name}" if path else room.name


@router.get("/found-near/{room_id}", response_model=list[FoundDeviceOut])
def found_near_room(room_id: int, hours: int = 24, db: Session = Depends(get_db)):
    """Crestron-Geraete ohne Raum, die der Agent eines PCs in diesem Raum zuletzt gefunden hat."""
    pcs = {d.id: d for d in db.scalars(select(Device).where(Device.kind == DeviceKind.mtr_pc))}
    mine = {str(i) for i, d in pcs.items() if d.room_id == room_id}
    if not mine:
        return []
    cutoff = (utcnow() - timedelta(hours=hours)).isoformat()
    out = []
    for d in db.scalars(select(Device).where(Device.kind == DeviceKind.cresnext, Device.room_id.is_(None))):
        seen = {k: v for k, v in ((d.details or {}).get("seen_by") or {}).items() if v >= cutoff}
        hits = [v for k, v in seen.items() if k in mine]
        if not hits:
            continue
        others = sorted({_room_label(pcs[int(k)].room) for k in seen if k not in mine and int(k) in pcs and pcs[int(k)].room})
        out.append(FoundDeviceOut(device=to_out(d), last_seen=max(hits), other_rooms=others))
    out.sort(key=lambda f: (len(f.other_rooms), f.device.model, f.device.name))
    return out


@router.post("/{device_id}/assign", response_model=DeviceOut)
def assign_room(device_id: int, body: AssignIn, db: Session = Depends(get_db)):
    d = db.get(Device, device_id)
    if d is None:
        raise HTTPException(404, "Geraet nicht gefunden")
    room = db.get(Location, body.room_id)
    if room is None or room.kind != LocationKind.room:
        raise HTTPException(400, "Geraete koennen nur einem Raum zugewiesen werden")
    d.room_id = room.id
    details = dict(d.details or {})
    details.pop("seen_by", None)
    d.details = details
    set_status(db, d, DeviceStatus.unknown, "Raum zugeordnet, wartet auf die nächste Meldung des Agents")
    db.commit()
    db.refresh(d)
    return to_out(d)


@router.get("/{device_id}", response_model=DeviceOut)
def get_device(device_id: int, db: Session = Depends(get_db)):
    d = db.get(Device, device_id)
    if d is None:
        raise HTTPException(404, "Geraet nicht gefunden")
    return to_out(d)


@router.put("/{device_id}", response_model=DeviceOut)
def update_device(device_id: int, body: DeviceIn, db: Session = Depends(get_db)):
    d = db.get(Device, device_id)
    if d is None:
        raise HTTPException(404, "Geraet nicht gefunden")
    _apply(db, d, body)
    db.commit()
    return to_out(d)


@router.delete("/{device_id}")
def delete_device(device_id: int, db: Session = Depends(get_db)):
    d = db.get(Device, device_id)
    if d is None:
        raise HTTPException(404, "Geraet nicht gefunden")
    db.delete(d)
    db.commit()
    return {"ok": True}


@router.get("/{device_id}/events", response_model=list[EventOut])
def device_events(device_id: int, limit: int = 100, db: Session = Depends(get_db)):
    q = (select(DeviceEvent).where(DeviceEvent.device_id == device_id)
         .order_by(DeviceEvent.ts.desc()).limit(min(limit, 1000)))
    return list(db.scalars(q))


@router.post("/{device_id}/agent-token")
def create_agent_token(device_id: int, db: Session = Depends(get_db)):
    """Erzeugt einen neuen Agent-Schluessel. Er wird nur dieses eine Mal angezeigt."""
    d = db.get(Device, device_id)
    if d is None:
        raise HTTPException(404, "Geraet nicht gefunden")
    token = new_agent_token()
    d.agent_token_hash = hash_token(token)
    db.commit()
    return {"token": token}


@router.post("/{device_id}/check", response_model=DeviceOut)
async def check_now(device_id: int, db: Session = Depends(get_db)):
    """Fragt ein Geraet sofort ab, statt auf den naechsten Durchlauf zu warten."""
    from ..collector.runner import check_device_by_id

    if db.get(Device, device_id) is None:
        raise HTTPException(404, "Geraet nicht gefunden")
    await check_device_by_id(device_id)
    db.expire_all()
    return to_out(db.get(Device, device_id))
