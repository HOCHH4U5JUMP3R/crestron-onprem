# Crestron On-Premise

Selbst gehostete Verwaltung für die Crestron-Teams-Rooms-Räume im Unternehmensnetz:
Geräteverwaltung, Monitoring, Raumverwaltung, Inventar und Auswertungen. Alle Daten bleiben im eigenen Netz.

> **Stand:** erstes Grundgerüst. Die Abfragen an Crestron-Geräte (CresNext-API) und Samsung-Displays (MDC)
> sind nach Herstellerdoku umgesetzt, aber noch nicht an echten Geräten getestet. Das passiert im Testraum.

## Aufbau

| Teil | Ordner | Aufgabe |
| --- | --- | --- |
| Backend | `backend/` | Python/FastAPI: API, Login, Datenmodell, Collector |
| Collector | `backend/app/collector/` | fragt die Geräte zyklisch ab: Ping, Samsung MDC (Port 1515), Crestron CresNext-API (HTTPS) |
| Webinterface | `frontend/` | Vue/TypeScript: Übersicht, Räume, Geräte, Inventar, Auswertung, Benutzer |
| Agent | `agent/` | PowerShell-Skript für die Teams-Rooms-PCs: Teams-App, Meeting aktiv, USB-Peripherie, Windows-Zustand |
| Werkzeuge | `tools/` | `port-test.ps1` prüft, welche Ports im Testraum offen sind |

Gerätetypen im System:

| Typ | Für | Abfrage |
| --- | --- | --- |
| Crestron (CresNext-API) | Touchpanels TS-1070/TS-1080, AirMedia AM-3100/3200 | HTTPS-Login am Gerät, liest Modell, Seriennummer, MAC, Firmware |
| Teams-Rooms-PC (Agent) | CCC-110-T, CCC-120-T, UC-Engine | Agent meldet sich jede Minute, inkl. USB-Peripherie und der per HDMI angeschlossenen Displays |
| Samsung-Display (MDC) | Samsung-Displays **mit** Netzwerkanschluss | TCP 1515: Ein/Aus, Seriennummer, Firmware, Modell, Temperatur. Bei euch derzeit nicht genutzt |
| Nur Ping | alles andere im Netz | Erreichbarkeit |
| Nur Inventar | Zubehör ohne Netz, z. B. AM-TX3-100 | keine Abfrage |

## Installation auf der VirtualBox-VM

1. **VM anlegen** auf dem Win11-Rechner: Ubuntu Server 24.04, 4 vCPU, 8–16 GB RAM, 100 GB Platte.
   Netzwerk auf **Netzwerkbrücke** stellen, damit die VM eine eigene IP im Konferenz-VLAN bekommt. Feste IP vergeben.
2. **Docker installieren** (in der VM):
   ```bash
   curl -fsSL https://get.docker.com | sudo sh
   sudo usermod -aG docker $USER   # danach neu anmelden
   ```
3. **Code holen und konfigurieren:**
   ```bash
   git clone https://github.com/HOCHH4U5JUMP3R/crestron-onprem.git
   cd crestron-onprem
   cp .env.example .env
   nano .env    # DB_PASSWORD, APP_SECRET (openssl rand -hex 32) und ADMIN_PASSWORD setzen
   ```
4. **Starten:**
   ```bash
   docker compose up -d --build
   ```
   Danach im Browser `http://<IP-der-VM>:8000` öffnen und mit `ADMIN_USERNAME`/`ADMIN_PASSWORD` anmelden.
   Unter „Benutzer“ das zweite Konto anlegen.
5. **Updates:** `git pull && docker compose up -d --build`

### Win11-Rechner als Host

- Energiesparmodus und Ruhezustand ausschalten, Neustarts durch Windows Update auf die Nacht legen.
- VM beim Hochfahren automatisch headless starten, z. B. per Aufgabenplanung beim Systemstart:
  `"C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" startvm "crestron-onprem" --type headless`

### Datensicherung

Tägliche Sicherung der Datenbank, z. B. per Cron in der VM auf ein Netzlaufwerk:
```bash
docker compose exec -T db pg_dump -U crestron crestron | gzip > /mnt/backup/crestron-$(date +%F).sql.gz
```

## Agent auf den Teams-Rooms-PCs

1. Im Webinterface das Gerät vom Typ „Teams-Rooms-PC (Agent)“ anlegen und auf der Geräteseite
   **Agent-Schlüssel erzeugen**. Der Schlüssel wird nur einmal angezeigt.
2. Den Ordner `agent/` auf den PC kopieren und als Administrator ausführen:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install-agent.ps1 -ServerUrl http://<IP-der-VM>:8000 -Token <Schlüssel> -ExpectedPeripherals "UC-SB1-CAM","AUDIO-POD"
   ```
3. Test ohne Senden: `powershell -File C:\ProgramData\CrestronOnPrem\mtr-agent.ps1 -DryRun`

Die Samsung-Displays hängen nicht im Netz. Der Agent liest sie über das HDMI-Kabel aus (Hersteller, Modell,
Seriennummer) und meldet eine Warnung, wenn weniger als `-ExpectedDisplays` (Standard 2) erkannt werden.
Ob ein Display gerade eingeschaltet ist, lässt sich so nicht sicher sagen: Im Standby melden viele Displays sich weiter.

Ob ein Meeting läuft, erkennt der Agent daran, dass Mikrofon oder Kamera gerade benutzt werden.
Das ist eine Näherung und wird im Testraum geprüft.

## Testraum: was zu prüfen ist

1. `tools/port-test.ps1` mit den IPs des Testraums auf dem Win11-Rechner laufen lassen.
2. **Crestron:** Port 443 zu Touchpanel und AirMedia muss offen sein. Eigenes Service-Konto anlegen, nicht das Standardkonto nutzen.
3. **Samsung QM:** Mit `mtr-agent.ps1 -DryRun` prüfen, ob beide Displays unter `displays` mit Seriennummer erscheinen.
   Danach ein Display ausschalten und ein HDMI-Kabel ziehen und schauen, was der Agent jeweils meldet.
4. Geräte im Webinterface anlegen und auf der Geräteseite **Jetzt abfragen** drücken. Fehler stehen direkt am Gerät.

## Entwicklung

```bash
# Backend
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
APP_SECRET=$(openssl rand -hex 32) ADMIN_PASSWORD=dev-passwort-123 uvicorn app.main:app --reload

# Webinterface (zweites Terminal, leitet /api an Port 8000 weiter)
cd frontend
npm install
npm run dev
```

Ohne `DATABASE_URL` nutzt das Backend eine lokale SQLite-Datei, im Betrieb PostgreSQL.

## Bekannte Grenzen

- Das Webinterface läuft vorerst über HTTP im VLAN. HTTPS mit einem Zertifikat der internen PKI ist der nächste Schritt.
- Tabellen werden beim Start angelegt; für spätere Änderungen am Datenmodell kommen Migrationen (Alembic) dazu.
- Firmware-Updates und Konfiguration der Geräte sind noch nicht enthalten.
