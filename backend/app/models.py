"""Datenmodell: Standorte/Gebaeude/Etagen/Raeume, Geraete, Ereignisse, Benutzer."""
from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class LocationKind(str, enum.Enum):
    site = "site"          # Standort
    building = "building"  # Gebaeude
    floor = "floor"        # Etage
    room = "room"          # Raum


class DeviceKind(str, enum.Enum):
    cresnext = "cresnext"        # Crestron mit CresNext-API (Touchpanel, AirMedia)
    samsung_mdc = "samsung_mdc"  # Samsung-Display mit MDC
    mtr_pc = "mtr_pc"            # Teams-Rooms-PC mit Agent
    ping = "ping"                # nur Erreichbarkeit pruefen
    manual = "manual"            # nur Inventar, keine Abfrage (z. B. USB-Zubehoer)


class DeviceStatus(str, enum.Enum):
    online = "online"
    warning = "warning"
    offline = "offline"
    unknown = "unknown"


STATUS_RANK = {
    DeviceStatus.offline: 3,
    DeviceStatus.warning: 2,
    DeviceStatus.unknown: 1,
    DeviceStatus.online: 0,
}


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Location(Base):
    __tablename__ = "locations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[LocationKind] = mapped_column(Enum(LocationKind, native_enum=False))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id", ondelete="CASCADE"), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    # Raeume: Anzeigename des Meetingraums in Outlook/Teams und E-Mail-Adresse der Raumressource
    resource_name: Mapped[str] = mapped_column(String(256), default="")
    resource_email: Mapped[str] = mapped_column(String(256), default="")
    # Crestron-Zugangsdaten fuer alles darunter; leer = vom uebergeordneten Eintrag geerbt
    credential_profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("credential_profiles.id", ondelete="SET NULL"), nullable=True)

    parent: Mapped[Location | None] = relationship(remote_side=[id], back_populates="children")
    children: Mapped[list[Location]] = relationship(back_populates="parent", cascade="all, delete-orphan")
    devices: Mapped[list[Device]] = relationship(back_populates="room")


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[DeviceKind] = mapped_column(Enum(DeviceKind, native_enum=False))
    ip: Mapped[str] = mapped_column(String(64), default="")
    room_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)

    # Inventar (wird vom Collector bzw. Agent gefuellt, kann auch von Hand gepflegt werden)
    model: Mapped[str] = mapped_column(String(128), default="")
    serial: Mapped[str] = mapped_column(String(128), default="")
    mac: Mapped[str] = mapped_column(String(64), default="")
    firmware: Mapped[str] = mapped_column(String(128), default="")
    hostname: Mapped[str] = mapped_column(String(128), default="")
    notes: Mapped[str] = mapped_column(Text, default="")

    # Zugang
    username: Mapped[str] = mapped_column(String(128), default="")
    password_enc: Mapped[str] = mapped_column(Text, default="")
    mdc_id: Mapped[int] = mapped_column(Integer, default=0)
    agent_token_hash: Mapped[str] = mapped_column(String(128), default="", index=True)

    # Zustand
    status: Mapped[DeviceStatus] = mapped_column(Enum(DeviceStatus, native_enum=False), default=DeviceStatus.unknown)
    status_reason: Mapped[str] = mapped_column(String(255), default="")
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_check: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    room: Mapped[Location | None] = relationship(back_populates="devices")
    events: Mapped[list[DeviceEvent]] = relationship(back_populates="device", cascade="all, delete-orphan")


class DeviceEvent(Base):
    """Zeitreihe fuer Analytics: Statuswechsel, Nutzung (z. B. Meeting aktiv), Inventaraenderungen."""

    __tablename__ = "device_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    type: Mapped[str] = mapped_column(String(32))   # status | usage | inventory
    key: Mapped[str] = mapped_column(String(64))    # z. B. status, meeting, firmware
    value: Mapped[str] = mapped_column(String(255), default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)

    device: Mapped[Device] = relationship(back_populates="events")


class AlertState(Base):
    """Offene Probleme eines Raums. raised_at gesetzt = Alarm ausgeloest (Problem besteht laenger als ALERT_DELAY)."""
    __tablename__ = "alert_states"

    room_id: Mapped[int] = mapped_column(ForeignKey("locations.id", ondelete="CASCADE"), primary_key=True)
    problems: Mapped[list] = mapped_column(JSON, default=list)
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    raised_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ack_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ack_by: Mapped[str] = mapped_column(String(64), default="")
    # Teams-Nachricht zum aktuellen Stand noch nicht zugestellt (wird im naechsten Durchlauf wiederholt)
    notify_pending: Mapped[bool] = mapped_column(default=False)


class AlertEvent(Base):
    """Verlauf: Alarm ausgeloest, geaendert, behoben, quittiert."""
    __tablename__ = "alert_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)
    room_name: Mapped[str] = mapped_column(String(128), default="")
    kind: Mapped[str] = mapped_column(String(16))   # raised | changed | resolved | ack
    problems: Mapped[list] = mapped_column(JSON, default=list)
    user: Mapped[str] = mapped_column(String(64), default="")


class CredentialProfile(Base):
    """Zugangsdaten fuer Crestron-Geraete (Touchpanel, AirMedia), zuweisbar an Standort, Gebaeude oder Raum."""
    __tablename__ = "credential_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    username: Mapped[str] = mapped_column(String(128), default="")
    password_enc: Mapped[str] = mapped_column(Text, default="")
    is_default: Mapped[bool] = mapped_column(default=False)


class Setting(Base):
    """Einstellungen aus dem Webinterface; ueberschreiben die Werte aus der .env."""
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
