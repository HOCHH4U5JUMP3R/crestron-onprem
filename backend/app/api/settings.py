"""Einstellungen und Crestron-Zugangsdaten im Webinterface."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import runtime_settings as rs
from ..auth import current_user
from ..db import get_db
from ..models import CredentialProfile, Device, Location
from ..security import encrypt

router = APIRouter(prefix="/api", tags=["Einstellungen"], dependencies=[Depends(current_user)])


@router.get("/settings")
def get_settings(db: Session = Depends(get_db)):
    return rs.describe(db)


@router.put("/settings")
def put_settings(values: dict, db: Session = Depends(get_db)):
    try:
        rs.update(db, values)
    except ValueError as e:
        raise HTTPException(422, e.args[0] if e.args else "ungueltig")
    return rs.describe(db)


@router.post("/settings/generate/{key}")
def generate(key: str, db: Session = Depends(get_db)):
    if key not in rs.GENERATABLE:
        raise HTTPException(404, "Fuer diese Einstellung kann kein Schluessel erzeugt werden")
    rs.generate(db, key)
    return rs.describe(db)


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    username: str = Field(default="", max_length=128)
    password: str | None = None   # None = unveraendert lassen
    is_default: bool = False


def _profile_out(db: Session, p: CredentialProfile) -> dict:
    used = db.scalar(select(func.count()).select_from(Location).where(Location.credential_profile_id == p.id))
    return {"id": p.id, "name": p.name, "username": p.username, "has_password": bool(p.password_enc),
            "is_default": p.is_default, "used_by": used or 0}


def _save(db: Session, p: CredentialProfile, body: ProfileIn) -> dict:
    clash = db.scalar(select(CredentialProfile).where(func.lower(CredentialProfile.name) == body.name.strip().lower()))
    if clash is not None and clash.id != p.id:
        raise HTTPException(400, "Ein Profil mit diesem Namen gibt es schon")
    p.name, p.username = body.name.strip(), body.username.strip()
    if body.password is not None:
        p.password_enc = encrypt(body.password)
    if body.is_default:
        for other in db.scalars(select(CredentialProfile).where(CredentialProfile.is_default)):
            other.is_default = False
    p.is_default = body.is_default
    if p.id is None:
        db.add(p)
    db.commit()
    return _profile_out(db, p)


@router.get("/credential-profiles")
def list_profiles(db: Session = Depends(get_db)):
    return [_profile_out(db, p) for p in db.scalars(select(CredentialProfile).order_by(CredentialProfile.name))]


@router.post("/credential-profiles", status_code=201)
def create_profile(body: ProfileIn, db: Session = Depends(get_db)):
    return _save(db, CredentialProfile(password_enc=""), body)


@router.put("/credential-profiles/{profile_id}")
def update_profile(profile_id: int, body: ProfileIn, db: Session = Depends(get_db)):
    p = db.get(CredentialProfile, profile_id)
    if p is None:
        raise HTTPException(404, "Nicht gefunden")
    return _save(db, p, body)


@router.delete("/credential-profiles/{profile_id}")
def delete_profile(profile_id: int, db: Session = Depends(get_db)):
    p = db.get(CredentialProfile, profile_id)
    if p is None:
        raise HTTPException(404, "Nicht gefunden")
    for loc in db.scalars(select(Location).where(Location.credential_profile_id == p.id)):
        loc.credential_profile_id = None
    db.delete(p)
    db.commit()
    return {"ok": True}


@router.get("/locations/{location_id}/credentials")
def location_credentials(location_id: int, db: Session = Depends(get_db)):
    """Welches Profil fuer diesen Eintrag gilt und woher es kommt."""
    loc = db.get(Location, location_id)
    if loc is None:
        raise HTTPException(404, "Nicht gefunden")
    p, source = rs.profile_for(db, loc)
    overrides = 0
    if loc.kind.value == "room":
        overrides = db.scalar(select(func.count()).select_from(Device).where(
            Device.room_id == loc.id, Device.username != "")) or 0
    return {"profile": _profile_out(db, p) if p else None,
            "source_id": source.id if source else None, "source_name": source.name if source else None,
            "device_overrides": overrides}
