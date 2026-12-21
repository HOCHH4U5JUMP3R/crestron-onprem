from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..db import get_db
from ..models import CredentialProfile, Location, LocationKind
from ..schemas import LocationIn, LocationOut

router = APIRouter(prefix="/api/locations", tags=["Standorte und Raeume"], dependencies=[Depends(current_user)])

# Welche Ebene unter welcher liegen darf
ALLOWED_PARENT = {
    LocationKind.site: {None},
    LocationKind.building: {LocationKind.site},
    LocationKind.floor: {LocationKind.building},
    LocationKind.room: {LocationKind.floor, LocationKind.building, LocationKind.site},
}


def _check_profile(db: Session, body: LocationIn) -> None:
    if body.credential_profile_id is not None and db.get(CredentialProfile, body.credential_profile_id) is None:
        raise HTTPException(400, "Zugangsdaten-Profil nicht gefunden")


def _check_parent(db: Session, body: LocationIn, self_id: int | None = None) -> None:
    _check_profile(db, body)
    parent = db.get(Location, body.parent_id) if body.parent_id else None
    if body.parent_id and parent is None:
        raise HTTPException(400, "Uebergeordneter Eintrag nicht gefunden")
    if (parent.kind if parent else None) not in ALLOWED_PARENT[body.kind]:
        raise HTTPException(400, "Diese Ebene passt nicht unter den gewaehlten Eintrag")
    node = parent
    while node is not None:
        if node.id == self_id:
            raise HTTPException(400, "Ein Eintrag kann nicht unter sich selbst liegen")
        node = node.parent


@router.get("", response_model=list[LocationOut])
def list_locations(db: Session = Depends(get_db)):
    return list(db.scalars(select(Location).order_by(Location.kind, Location.name)))


@router.post("", response_model=LocationOut, status_code=201)
def create_location(body: LocationIn, db: Session = Depends(get_db)):
    _check_parent(db, body)
    loc = Location(**body.model_dump())
    db.add(loc)
    db.commit()
    return loc


@router.put("/{location_id}", response_model=LocationOut)
def update_location(location_id: int, body: LocationIn, db: Session = Depends(get_db)):
    loc = db.get(Location, location_id)
    if loc is None:
        raise HTTPException(404, "Nicht gefunden")
    _check_parent(db, body, self_id=loc.id)
    for k, v in body.model_dump().items():
        setattr(loc, k, v)
    db.commit()
    return loc


@router.delete("/{location_id}")
def delete_location(location_id: int, db: Session = Depends(get_db)):
    loc = db.get(Location, location_id)
    if loc is None:
        raise HTTPException(404, "Nicht gefunden")
    db.delete(loc)
    db.commit()
    return {"ok": True}
