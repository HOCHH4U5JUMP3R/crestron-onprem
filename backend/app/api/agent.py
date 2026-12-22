"""Empfang der Meldungen des PowerShell-Agents auf den Teams-Rooms-PCs."""
import hmac
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import Device, DeviceKind, DeviceStatus, Location, utcnow
from ..schemas import AgentEnroll, AgentReport
from ..runtime_settings import credentials_for_room
from ..security import decrypt, hash_token, new_agent_token
from ..services import apply_agent_crestron, normalize_mac, room_crestron_macs, set_status, set_usage, update_inventory

router = APIRouter(prefix="/api/agent", tags=["Agent"])


def _agent_device(token: str, db: Session) -> Device:
    if not token:
        raise HTTPException(401, "Agent-Schluessel fehlt")
    device = db.scalar(select(Device).where(Device.agent_token_hash == hash_token(token)))
    if device is None:
        raise HTTPException(401, "Unbekannter Agent-Schluessel")
    return device


def _short(host: str) -> str:
    return (host or "").strip().split(".")[0].lower()


@router.post("/enroll")
def enroll(body: AgentEnroll, x_enroll_key: str = Header(default=""), db: Session = Depends(get_db)):
    """Selbstanmeldung eines Agents mit dem gemeinsamen Registrierungsschluessel.

    Der PC wird ueber seinen Hostnamen (sonst die Seriennummer) wiedererkannt oder neu angelegt,
    ohne Raum. Er bekommt einen eigenen Agent-Schluessel; ein frueherer wird damit ungueltig.
    """
    if not settings.agent_enroll_key or not hmac.compare_digest(x_enroll_key, settings.agent_enroll_key):
        raise HTTPException(401, "Registrierung nicht erlaubt")
    host = body.hostname.strip()
    pcs = list(db.scalars(select(Device).where(Device.kind == DeviceKind.mtr_pc)))
    # Wiedererkennen: Hostname, sonst Seriennummer (PC umbenannt), sonst Geraetename
    device = next((d for d in pcs if _short(d.hostname) and _short(d.hostname) == _short(host)), None) \
        or next((d for d in pcs if body.serial.strip() and d.serial == body.serial.strip()), None) \
        or next((d for d in pcs if d.name.lower() == host.lower()), None)
    if device is None:
        device = Device(name=host, kind=DeviceKind.mtr_pc, hostname=host, details={})
        db.add(device)
        db.flush()
    update_inventory(db, device, {"hostname": host, "serial": body.serial, "mac": normalize_mac(body.mac),
                                  "model": body.model})
    token = new_agent_token()
    device.agent_token_hash = hash_token(token)
    db.commit()
    return {"token": token, "device_id": device.id}


@router.get("/config")
def config(x_agent_token: str = Header(default=""), db: Session = Depends(get_db)):
    """Einstellungen fuer den Agent, die zentral gepflegt werden (u. a. das Crestron-Admin-Konto)."""
    device = _agent_device(x_agent_token, db)
    room = db.get(Location, device.room_id) if device.room_id else None
    user, password = credentials_for_room(db, room)
    # Geraete mit eigenen Zugangsdaten (auf der Geraeteseite gepflegt), erkannt an der MAC-Adresse
    overrides = []
    if room is not None:
        for d in db.scalars(select(Device).where(Device.room_id == room.id, Device.kind == DeviceKind.cresnext,
                                                 Device.username != "")):
            if normalize_mac(d.mac):
                overrides.append({"mac": normalize_mac(d.mac), "username": d.username,
                                  "password": decrypt(d.password_enc)})
    return {
        "crestron_username": user,
        "crestron_password": password,
        "device_credentials": overrides,
        "crestron_verify_tls": settings.cresnext_verify_tls,
        # Nur diese Geraete (und mit dem PC verbundene) fragt der Agent per API ab
        "room_macs": room_crestron_macs(db, device.room_id),
    }


def _check_same_pc(db: Session, device: Device, hostname: str) -> None:
    """Ein Agent-Schluessel gehoert genau einem PC.

    Meldet sich ein anderer Hostname mit dem Schluessel (z. B. kopierte agent-config.json oder
    vertauschter -Token), wird die Meldung abgelehnt, statt die Daten zweier PCs zu vermischen.
    Der Agent meldet sich dann mit dem Registrierungsschluessel neu an und bekommt einen eigenen Eintrag.
    """
    if not hostname or not device.hostname or _short(hostname) == _short(device.hostname):
        return
    details = dict(device.details or {})
    details["token_conflict"] = {"hostname": hostname[:128], "at": utcnow().isoformat()}
    device.details = details
    db.commit()
    raise HTTPException(409, f"Agent-Schluessel gehoert zu {device.hostname}, nicht zu {hostname}. "
                             "Agent mit -EnrollKey neu installieren.")


@router.post("/report")
def report(body: AgentReport, x_agent_token: str = Header(default=""), db: Session = Depends(get_db)):
    device = _agent_device(x_agent_token, db)
    _check_same_pc(db, device, body.hostname)

    model = " ".join(p for p in (body.manufacturer, body.model) if p).strip()
    update_inventory(db, device, {"hostname": body.hostname, "serial": body.serial, "model": model,
                                  "firmware": body.os_version, "mac": normalize_mac(body.mac)})
    if body.ip:
        device.ip = body.ip[:64]

    details = dict(device.details or {})
    old_account, old_display = details.get("mtr_account") or "", details.get("mtr_display_name") or ""
    details.update({
        "uptime_seconds": body.uptime_seconds,
        "mtr_app_running": body.mtr_app_running,
        "mtr_app_version": body.mtr_app_version,
        "pending_reboot": body.pending_reboot,
        "disk_free_gb": body.disk_free_gb,
        "peripherals": [p.model_dump() for p in body.peripherals],
        "displays": [d.model_dump() for d in body.displays],
        "expected_displays": body.expected_displays,
        "cameras": body.cameras,
        "microphones": body.microphones,
        "speakers": body.speakers,
        "agent_errors": body.errors,
        "call_state": body.call_state,
        "mtr_hardware": body.mtr_hardware,
        "mtr_account": body.mtr_account,
        "mtr_display_name": body.mtr_display_name,
        "mtr_hardware_at": body.mtr_hardware_at,
    })
    device.details = details
    # Meeting-Wechsel mit ihrem echten Zeitpunkt, damit auch kurze Meetings zwischen zwei Meldungen zaehlen
    for ev in sorted(body.call_events, key=lambda e: e.ts):
        if ev.state == "InACall":
            set_usage(db, device, "in_meeting", True, ev.ts)
        elif ev.state in ("PostCall", "Idle"):
            set_usage(db, device, "in_meeting", False, ev.ts)
    if body.in_meeting is not None:
        set_usage(db, device, "in_meeting", body.in_meeting)
    # Ressourcenkonto der App beim Raum eintragen. Ueberschrieben wird nur, was leer ist oder vom Agent stammt
    # (gleich dem zuletzt gemeldeten Konto); von Hand eingetragene Werte bleiben.
    if device.room_id and (body.mtr_account or body.mtr_display_name):
        room = db.get(Location, device.room_id)
        if room is not None:
            if body.mtr_account and (not room.resource_email or room.resource_email == old_account[:256]):
                room.resource_email = body.mtr_account[:256]
            if body.mtr_display_name and (not room.resource_name or room.resource_name == old_display[:256]):
                room.resource_name = body.mtr_display_name[:256]
    if body.crestron_discovery_ran:
        apply_agent_crestron(db, device, body.crestron_devices)

    problems = []
    conflict = (device.details or {}).get("token_conflict")
    if conflict:
        try:
            recent = utcnow() - datetime.fromisoformat(conflict["at"]) < timedelta(seconds=settings.agent_timeout * 2)
        except (KeyError, ValueError):
            recent = False
        if recent:
            problems.append(f"Agent-Schluessel wird auch von {conflict.get('hostname')} benutzt")
    if body.mtr_app_running is False:
        problems.append("Teams-Rooms-App läuft nicht")
    bad = [p.name for p in body.peripherals if p.status and p.status.upper() not in ("OK", "UNKNOWN")]
    if bad:
        problems.append("Peripherie mit Fehler: " + ", ".join(bad[:5]))
    mtr_labels = {"Camera": "Kamera", "Conference Microphone": "Mikrofon", "Conference Speaker": "Lautsprecher"}
    if body.mtr_hardware and body.expect_audio_video:
        # Sicht der Teams-Rooms-App hat Vorrang vor der eigenen Geraetesuche
        for key, label in mtr_labels.items():
            if (body.mtr_hardware.get(key) or "").lower() == "unhealthy":
                problems.append(f"{label} nicht verfügbar")
    elif body.expect_audio_video:
        for found, label in ((body.cameras, "Kamera"), (body.microphones, "Mikrofon"),
                             (body.speakers, "Lautsprecher")):
            if found is not None and not found:
                problems.append(f"{label} nicht verfügbar")
    active_displays = [d for d in body.displays if d.active is not False]
    if body.expected_displays and len(active_displays) < body.expected_displays:
        problems.append(f"Nur {len(active_displays)} von {body.expected_displays} Displays erkannt")
    if body.disk_free_gb is not None and body.disk_free_gb < 5:
        problems.append(f"Wenig Speicher frei ({body.disk_free_gb:.1f} GB)")

    set_status(db, device, DeviceStatus.warning if problems else DeviceStatus.online, "; ".join(problems))
    db.commit()
    return {"ok": True}
