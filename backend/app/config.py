"""Konfiguration aus Umgebungsvariablen."""
import os


def _bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "ja"}


class Settings:
    def __init__(self) -> None:
        self.database_url = os.environ.get("DATABASE_URL", "sqlite:///./crestron-onprem.db")
        # Geheimer Schluessel fuer Sitzungs-Cookies und die Verschluesselung der Geraete-Passwoerter.
        self.secret_key = os.environ.get("APP_SECRET", "")
        self.admin_username = os.environ.get("ADMIN_USERNAME", "admin")
        self.admin_password = os.environ.get("ADMIN_PASSWORD", "")
        # Abfrageintervall des Collectors in Sekunden.
        self.collector_interval = int(os.environ.get("COLLECTOR_INTERVAL", "60"))
        self.collector_enabled = _bool("COLLECTOR_ENABLED", True)
        # Crestron-Geraete nutzen selbstsignierte Zertifikate. Nur einschalten, wenn
        # die Geraete Zertifikate der internen PKI haben.
        self.cresnext_verify_tls = _bool("CRESNEXT_VERIFY_TLS", False)
        # Einheitliches Admin-Konto der Crestron-Geraete. Der Agent in jedem Raum holt es sich
        # vom Server und fragt damit Touchpanel und AirMedia im eigenen Netz ab.
        # Gemeinsamer Registrierungsschluessel: Agents melden sich damit selbst an und
        # bekommen einen eigenen Schluessel. Leer = Registrierung abgeschaltet.
        self.agent_enroll_key = os.environ.get("AGENT_ENROLL_KEY", "")
        # Alarme in einen Teams-Kanal (Workflows: "Beim Empfang einer Webhookanfrage in einem Kanal posten")
        self.teams_webhook_url = os.environ.get("TEAMS_WEBHOOK_URL", "")
        # Ein Problem muss so lange bestehen, bevor ein Alarm rausgeht (vermeidet Meldungen bei kurzen Aussetzern)
        self.alert_delay = int(os.environ.get("ALERT_DELAY", "300"))
        # Adresse des Webinterfaces fuer den Link in der Nachricht, z. B. http://crestron-mgmt
        self.public_url = os.environ.get("PUBLIC_URL", "").rstrip("/")
        # Schluessel fuer die Wandanzeige (#/wall?key=...): Uebersicht und Alarme ohne Anmeldung, nur lesen
        self.kiosk_key = os.environ.get("KIOSK_KEY", "")
        # Zeitzone fuer Tages- und Wochengrenzen in Auswertungen
        self.timezone = os.environ.get("TIMEZONE", "Europe/Berlin")
        # Arbeitszeit fuer die Auslastung: Mo-Fr (1-5) von WORK_START bis WORK_END Uhr
        self.work_start = int(os.environ.get("WORK_START", "7"))
        self.work_end = int(os.environ.get("WORK_END", "18"))
        self.work_days = [int(x) for x in os.environ.get("WORK_DAYS", "1,2,3,4,5").split(",") if x.strip()]
        self.crestron_username = os.environ.get("CRESTRON_USERNAME", "")
        self.crestron_password = os.environ.get("CRESTRON_PASSWORD", "")
        # Ein Teams-Rooms-PC gilt als offline, wenn der Agent so lange nichts gemeldet hat.
        self.agent_timeout = int(os.environ.get("AGENT_TIMEOUT", "300"))
        self.static_dir = os.environ.get("STATIC_DIR", "")
        self.cookie_secure = _bool("COOKIE_SECURE", False)


settings = Settings()
