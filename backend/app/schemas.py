from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from .models import DeviceKind, DeviceStatus, LocationKind


class LoginIn(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str


class UserCreate(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=10)


class PasswordChange(BaseModel):
    old_password: str
    new_password: str = Field(min_length=10)


class LocationIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    kind: LocationKind
    parent_id: int | None = None
    notes: str = ""
    resource_name: str = Field(default="", max_length=256)
    resource_email: str = Field(default="", max_length=256)
    credential_profile_id: int | None = None


class LocationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    kind: LocationKind
    parent_id: int | None
    notes: str
    resource_name: str = ""
    resource_email: str = ""
    credential_profile_id: int | None = None


class DeviceIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    kind: DeviceKind
    ip: str = ""
    room_id: int | None = None
    model: str = ""
    serial: str = ""
    mac: str = ""
    firmware: str = ""
    hostname: str = ""
    notes: str = ""
    username: str = ""
    # Leer lassen = Passwort nicht aendern
    password: str | None = None
    mdc_id: int = 0


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    kind: DeviceKind
    ip: str
    room_id: int | None
    model: str
    serial: str
    mac: str
    firmware: str
    hostname: str
    notes: str
    username: str
    has_password: bool = False
    mdc_id: int
    has_agent_token: bool = False
    status: DeviceStatus
    status_reason: str
    last_seen: datetime | None
    last_check: datetime | None
    details: dict


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    device_id: int
    ts: datetime
    type: str
    key: str
    value: str
    data: dict


class RoomCell(BaseModel):
    """Eine Ampel in der Raumtabelle. state: online | warning | offline | unknown | none (nicht vorhanden)."""
    state: str = "none"
    text: str = ""
    device_id: int | None = None


class RoomOverview(BaseModel):
    id: int
    name: str
    path: str
    status: DeviceStatus
    device_count: int
    offline_count: int
    in_meeting: bool
    # vom Agent des Teams-Rooms-PCs im Raum (None = kein PC mit Agent)
    pc_uptime_seconds: int | None = None
    pc_disk_free_gb: float | None = None
    status_reason: str = ""
    resource_name: str = ""
    resource_email: str = ""
    # Ampeln je Bereich: pc, touchpanel, airmedia, camera, microphone, speaker, displays
    cells: dict[str, RoomCell] = {}


class AgentPeripheral(BaseModel):
    name: str
    status: str = ""
    device_class: str = ""
    instance_id: str = ""


class AgentDisplay(BaseModel):
    manufacturer: str = ""
    model: str = ""
    serial: str = ""
    active: bool | None = None
    connection: str = ""


class AgentCrestronDevice(BaseModel):
    """Ein Crestron-Geraet, das der Agent im Netz seines Raums gefunden hat."""
    ip: str = ""
    hostname: str = ""
    mac: str = ""
    model: str = ""
    serial: str = ""
    firmware: str = ""
    # Antwort der Autodiscovery, z. B. "TS-1080-UC-B [v3.001.0024 ...] @E-00107f..."
    discovery: str = ""
    # True = CresNext-Abfrage ok, False = fehlgeschlagen, None = nicht versucht (keine Zugangsdaten)
    api_ok: bool | None = None
    api_error: str = ""
    # Geraet hat eine Netzwerkverbindung zu diesem PC (z. B. das Touchpanel des Raums)
    paired: bool = False


class AgentEnroll(BaseModel):
    hostname: str = Field(min_length=1, max_length=128)
    serial: str = ""
    mac: str = ""
    model: str = ""


class AgentCallEvent(BaseModel):
    ts: datetime
    state: str


class AgentReport(BaseModel):
    hostname: str = ""
    ip: str = ""
    mac: str = ""
    model: str = ""
    manufacturer: str = ""
    serial: str = ""
    os_version: str = ""
    uptime_seconds: int | None = None
    mtr_app_running: bool | None = None
    mtr_app_version: str = ""
    in_meeting: bool | None = None
    # Anrufstatus der Teams-Rooms-App (InACall, PostCall, Idle) und die Wechsel seit dem letzten Lauf
    call_state: str | None = None
    call_events: list[AgentCallEvent] = []
    # Hardware-Pruefung der Teams-Rooms-App, z. B. {"Camera": "Healthy", "Conference Speaker": "Unhealthy"}
    mtr_hardware: dict[str, str] | None = None
    # Ressourcenkonto der Teams-Rooms-App (aus dem Ereignisprotokoll): E-Mail und Anzeigename
    mtr_account: str = ""
    mtr_display_name: str = ""
    mtr_hardware_at: str | None = None
    pending_reboot: bool | None = None
    disk_free_gb: float | None = None
    peripherals: list[AgentPeripheral] = []
    # Displays, die Windows ueber HDMI erkennt (aus den EDID-Daten)
    displays: list[AgentDisplay] = []
    expected_displays: int | None = None
    # None = aelterer Agent ohne diese Pruefung
    cameras: list[str] | None = None
    microphones: list[str] | None = None
    speakers: list[str] | None = None
    expect_audio_video: bool = False
    # Crestron-Geraete im Raum; nur auswerten, wenn der Agent die Suche wirklich ausgefuehrt hat
    crestron_discovery_ran: bool = False
    crestron_devices: list[AgentCrestronDevice] = []
    errors: list[str] = []
