"""Collector: fragt alle Geraete zyklisch ab und schreibt Status, Inventar und Ereignisse."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select

from ..config import settings
from ..db import SessionLocal
from ..models import Device, DeviceKind, DeviceStatus, utcnow
from ..security import decrypt
from ..services import set_status, update_inventory
from . import cresnext, samsung_mdc
from .ping import ping, tcp_open

log = logging.getLogger("collector")
MAX_PARALLEL = 50


@dataclass
class Target:
    id: int
    kind: DeviceKind
    ip: str
    username: str
    password: str
    mdc_id: int
    last_seen: object
    # Geraete, die der Agent eines Teams-Rooms-PCs im Raum abfragt (Zeitpunkt der letzten Meldung)
    agent_report_at: str = ""


@dataclass
class Result:
    # None = Zustand nicht aendern (z. B. Teams-Rooms-PC, dessen Agent sich gerade gemeldet hat)
    status: DeviceStatus | None
    reason: str = ""
    inventory: dict | None = None
    details: dict | None = None


def _load(device_id: int | None = None) -> list[Target]:
    with SessionLocal() as db:
        q = select(Device).where(Device.kind != DeviceKind.manual)
        if device_id is not None:
            q = q.where(Device.id == device_id)
        from ..runtime_settings import credentials_for_room
        out = []
        for d in db.scalars(q):
            user, password = d.username, decrypt(d.password_enc)
            if d.kind == DeviceKind.cresnext and not user:
                user, password = credentials_for_room(db, d.room)   # Profil von Raum/Gebaeude/Standort
            out.append(Target(d.id, d.kind, d.ip, user, password, d.mdc_id, d.last_seen,
                              str((d.details or {}).get("agent_report_at") or "")))
        return out


def _fresh(ts) -> bool:
    if isinstance(ts, str):
        try:
            ts = datetime.fromisoformat(ts)
        except ValueError:
            return False
    if ts is None:
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return utcnow() - ts < timedelta(seconds=settings.agent_timeout)


async def _reachable(ip: str, ports: tuple[int, ...]) -> bool:
    if await ping(ip):
        return True
    for p in ports:
        if await tcp_open(ip, p):
            return True
    return False


async def probe(t: Target) -> Result:
    if t.kind == DeviceKind.ping:
        return Result(DeviceStatus.online if await _reachable(t.ip, (443, 80, 22)) else DeviceStatus.offline,
                      "" if t.ip else "Keine IP-Adresse")

    if t.kind == DeviceKind.samsung_mdc:
        try:
            info = await samsung_mdc.query(t.ip, t.mdc_id)
        except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError, samsung_mdc.MdcError) as e:
            if await _reachable(t.ip, ()):
                return Result(DeviceStatus.warning, f"Erreichbar, aber MDC antwortet nicht ({e.__class__.__name__})")
            return Result(DeviceStatus.offline, "Nicht erreichbar")
        details = {"power_on": info.power_on, "temperature_c": info.temperature_c}
        return Result(DeviceStatus.online, "", {"model": info.model, "serial": info.serial,
                                                "firmware": info.firmware}, details)

    if t.kind == DeviceKind.cresnext and t.agent_report_at:
        # Wird vom Agent im Raum abgefragt; der Server erreicht das Geraet evtl. gar nicht.
        if _fresh(t.agent_report_at):
            return Result(None)
        return Result(DeviceStatus.unknown, "Der Agent im Raum meldet sich nicht")

    if t.kind == DeviceKind.cresnext:
        if not t.username:
            ok = await _reachable(t.ip, (443,))
            return Result(DeviceStatus.warning if ok else DeviceStatus.offline,
                          "Keine Zugangsdaten hinterlegt" if ok else "Nicht erreichbar")
        try:
            info = await cresnext.query(t.ip, t.username, t.password, settings.cresnext_verify_tls)
        except (httpx.HTTPError, cresnext.CresNextError, ValueError) as e:
            if await _reachable(t.ip, (443, 41794)):
                return Result(DeviceStatus.warning, f"Erreichbar, aber API-Abfrage fehlgeschlagen: {e}"[:250])
            return Result(DeviceStatus.offline, "Nicht erreichbar")
        return Result(DeviceStatus.online, "", {"model": info.model, "serial": info.serial, "mac": info.mac,
                                                "firmware": info.firmware, "hostname": info.hostname},
                      {"cresnext": info.raw})

    if t.kind == DeviceKind.mtr_pc:
        # Der Zustand kommt vom Agent. Hier wird nur geprueft, ob der Agent sich noch meldet.
        if _fresh(t.last_seen):
            return Result(None)
        reachable = await _reachable(t.ip, ()) if t.ip else False
        return Result(DeviceStatus.warning if reachable else DeviceStatus.offline,
                      "Erreichbar, aber der Agent meldet sich nicht" if reachable else "Agent meldet sich nicht")

    return Result(DeviceStatus.unknown, "Unbekannter Geraetetyp")


def _store(device_id: int, result: Result) -> None:
    if result.status is None:
        return  # Zustand bleibt, wie ihn der Agent gemeldet hat
    with SessionLocal() as db:
        d = db.get(Device, device_id)
        if d is None:
            return
        if result.inventory:
            update_inventory(db, d, result.inventory)
        if result.details:
            details = dict(d.details or {})
            details.update(result.details)
            d.details = details
        set_status(db, d, result.status, result.reason)
        db.commit()


async def _check(t: Target, sem: asyncio.Semaphore) -> None:
    async with sem:
        try:
            result = await probe(t)
        except Exception as e:  # ein Geraet darf den Durchlauf nicht abbrechen
            log.exception("Abfrage von Geraet %s fehlgeschlagen", t.id)
            result = Result(DeviceStatus.warning, f"Interner Fehler: {e}"[:250])
    await asyncio.to_thread(_store, t.id, result)


async def run_once() -> int:
    targets = await asyncio.to_thread(_load)
    sem = asyncio.Semaphore(MAX_PARALLEL)
    await asyncio.gather(*(_check(t, sem) for t in targets))
    return len(targets)


async def check_device_by_id(device_id: int) -> None:
    for t in await asyncio.to_thread(_load, device_id):
        await _check(t, asyncio.Semaphore(1))


def _alerts() -> int:
    from ..alerts import evaluate
    with SessionLocal() as db:
        return evaluate(db)


async def loop() -> None:
    log.info("Collector gestartet, Intervall %s s", settings.collector_interval)
    while True:
        try:
            n = await run_once()
            log.info("Durchlauf fertig, %s Geraete abgefragt", n)
        except Exception:
            log.exception("Collector-Durchlauf fehlgeschlagen")
        try:
            sent = await asyncio.to_thread(_alerts)
            if sent:
                log.info("%s Teams-Nachricht(en) verschickt", sent)
        except Exception:
            log.exception("Alarmpruefung fehlgeschlagen")
        await asyncio.sleep(settings.collector_interval)
