"""Einstellungen, die im Webinterface gepflegt werden.

Die .env liefert die Startwerte. Was im Webinterface gespeichert wird, liegt in der Tabelle settings und
ueberschreibt den Wert aus der .env, bis es dort wieder auf "Standard" zurueckgesetzt wird. Pflichtwerte wie
Datenbank, APP_SECRET und erster Administrator bleiben in der .env.
"""
from __future__ import annotations

import os
import secrets
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings, settings
from .models import CredentialProfile, Location, Setting
from .security import decrypt, encrypt


def _int(lo: int, hi: int):
    def parse(v) -> int:
        n = int(v)
        if not lo <= n <= hi:
            raise ValueError(f"erlaubt: {lo} bis {hi}")
        return n
    return parse


def _days(v) -> list[int]:
    items = v if isinstance(v, list) else str(v).split(",")
    days = sorted({int(x) for x in items if str(x).strip()})
    if not days or any(d < 1 or d > 7 for d in days):
        raise ValueError("Wochentage 1 (Mo) bis 7 (So)")
    return days


def _tz(v) -> str:
    ZoneInfo(str(v))
    return str(v)


def _text(max_len: int):
    def parse(v) -> str:
        s = str(v or "").strip()
        if len(s) > max_len:
            raise ValueError(f"hoechstens {max_len} Zeichen")
        return s
    return parse


def _url(v) -> str:
    s = _text(2000)(v)
    if s and not s.startswith(("http://", "https://")):
        raise ValueError("muss mit http:// oder https:// beginnen")
    return s.rstrip("/") if s else s


# Schluessel -> (Attribut in settings, Umgebungsvariable, Pruefung)
EDITABLE = {
    "agent_enroll_key": ("agent_enroll_key", "AGENT_ENROLL_KEY", _text(200)),
    "agent_timeout": ("agent_timeout", "AGENT_TIMEOUT", _int(60, 86400)),
    "kiosk_key": ("kiosk_key", "KIOSK_KEY", _text(200)),
    "public_url": ("public_url", "PUBLIC_URL", _url),
    "alert_delay": ("alert_delay", "ALERT_DELAY", _int(0, 86400)),
    "teams_webhook_url": ("teams_webhook_url", "TEAMS_WEBHOOK_URL", _url),
    "timezone": ("timezone", "TIMEZONE", _tz),
    "work_start": ("work_start", "WORK_START", _int(0, 23)),
    "work_end": ("work_end", "WORK_END", _int(1, 24)),
    "work_days": ("work_days", "WORK_DAYS", _days),
}
GENERATABLE = {"agent_enroll_key": 24, "kiosk_key": 16}

_env_defaults = Settings()


def _to_text(v) -> str:
    return ",".join(str(x) for x in v) if isinstance(v, list) else str(v)


def apply(db: Session) -> None:
    """Werte aus der Datenbank in settings uebernehmen; fehlende auf den .env-Wert zuruecksetzen."""
    rows = {r.key: r.value for r in db.scalars(select(Setting))}
    for key, (attr, _env, parse) in EDITABLE.items():
        if key in rows:
            try:
                setattr(settings, attr, parse(rows[key]))
                continue
            except (ValueError, KeyError):
                pass
        setattr(settings, attr, getattr(_env_defaults, attr))


def describe(db: Session) -> dict:
    rows = {r.key for r in db.scalars(select(Setting))}
    return {key: {"value": getattr(settings, attr), "source": "web" if key in rows else "env",
                  "env": getattr(_env_defaults, attr)}
            for key, (attr, _env, _p) in EDITABLE.items()}


def update(db: Session, values: dict) -> None:
    """values: Schluessel -> neuer Wert; None = auf den .env-Wert zuruecksetzen. Wirft ValueError bei Fehlern."""
    work_start = values.get("work_start", settings.work_start)
    work_end = values.get("work_end", settings.work_end)
    errors = {}
    parsed = {}
    for key, value in values.items():
        if key not in EDITABLE:
            errors[key] = "unbekannte Einstellung"
            continue
        if value is None:
            parsed[key] = None
            continue
        try:
            parsed[key] = EDITABLE[key][2](value)
        except (ValueError, KeyError) as e:
            errors[key] = str(e) or "ungueltig"
    try:
        if work_start is not None and work_end is not None and int(work_end) <= int(work_start):
            errors["work_end"] = "muss nach dem Beginn liegen"
    except ValueError:
        pass
    if errors:
        raise ValueError(errors)
    for key, value in parsed.items():
        row = db.get(Setting, key)
        if value is None:
            if row is not None:
                db.delete(row)
        elif row is None:
            db.add(Setting(key=key, value=_to_text(value)))
        else:
            row.value = _to_text(value)
    db.commit()
    apply(db)


def generate(db: Session, key: str) -> str:
    value = secrets.token_hex(GENERATABLE[key])
    update(db, {key: value})
    return value


# --- Crestron-Zugangsdaten ---

def seed_default_profile(db: Session) -> None:
    """Beim ersten Start das Konto aus der .env als Profil "Standard" uebernehmen."""
    if db.scalar(select(CredentialProfile).limit(1)) is not None:
        return
    user = os.environ.get("CRESTRON_USERNAME", "")
    if user:
        db.add(CredentialProfile(name="Standard", username=user,
                                 password_enc=encrypt(os.environ.get("CRESTRON_PASSWORD", "")), is_default=True))
        db.commit()


def profile_for(db: Session, location: Location | None) -> tuple[CredentialProfile | None, Location | None]:
    """Profil eines Eintrags: eigenes, sonst vom naechsten uebergeordneten, sonst das Standardprofil."""
    node = location
    while node is not None:
        if node.credential_profile_id:
            p = db.get(CredentialProfile, node.credential_profile_id)
            if p is not None:
                return p, node
        node = node.parent
    return db.scalar(select(CredentialProfile).where(CredentialProfile.is_default)), None


def credentials_for_room(db: Session, room: Location | None) -> tuple[str, str]:
    p, _ = profile_for(db, room)
    if p is not None:
        return p.username, decrypt(p.password_enc)
    return settings.crestron_username, settings.crestron_password
