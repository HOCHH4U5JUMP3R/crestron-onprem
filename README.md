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
   Danach im Browser `http://<IP-der-VM>` öffnen und mit `ADMIN_USERNAME`/`ADMIN_PASSWORD` anmelden.
   Unter „Benutzer“ das zweite Konto anlegen. Der Dienst läuft auf Port 80; ein anderer Port lässt sich
   mit `HTTP_PORT` in `.env` einstellen. Ist auf der VM die Firewall aktiv: `sudo ufw allow 80/tcp`.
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
2. Den Ordner `agent/` auf den PC kopieren und in einer PowerShell als Administrator ausführen:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install-agent.ps1 -ServerUrl http://<IP-der-VM> -Token <Schlüssel>
   ```
   Das Skript kopiert den Agent nach `C:\ProgramData\CrestronOnPrem` (nur SYSTEM und Administratoren
   dürfen den Ordner lesen, weil der Schlüssel darin liegt) und richtet die geplante Aufgabe
   **CrestronOnPrem-Agent** ein. Sie startet den Agent jede Minute unter dem Konto SYSTEM; zu sehen in
   der Aufgabenplanung (`taskschd.msc`). Erneutes Ausführen aktualisiert Agent, Konfiguration und Aufgabe.
3. Test ohne Senden:
   ```powershell
   powershell -ExecutionPolicy Bypass -File C:\ProgramData\CrestronOnPrem\mtr-agent.ps1 -DryRun
   ```
   Solange ein Administrator am PC angemeldet ist, läuft die Teams-Rooms-App nicht (`mtr_app_running: false`).
4. Prüfen, ob die Aufgabe meldet:
   ```powershell
   Get-ScheduledTaskInfo -TaskName 'CrestronOnPrem-Agent' | Format-List LastRunTime, LastTaskResult
   ```
   `0` = erfolgreich, `267009` = läuft gerade. Hängt sie dauerhaft, erreicht der PC den Server nicht:
   `Test-NetConnection <IP-der-VM> -Port 80`.

Einstellungen stehen in `C:\ProgramData\CrestronOnPrem\agent-config.json` und werden bei jedem Lauf neu gelesen:

| Wert | Bedeutung |
| --- | --- |
| `ServerUrl` | Adresse des Servers, z. B. `http://10.0.0.50` |
| `Token` | Agent-Schlüssel aus dem Webinterface |
| `ExpectedPeripherals` | Namensteile, die im Windows-Gerätenamen eines angeschlossenen Geräts vorkommen müssen; fehlt eines, meldet der Agent `MISSING`. Vorerst leer lassen, siehe unten |
| `ExpectedDisplays` | erwartete Anzahl Displays (Standard 2); `0` schaltet die Prüfung ab, z. B. für Tests am Arbeitsplatz |

**Achtung bei `ExpectedPeripherals`:** Die Crestron-Treiber legen virtuelle Geräte wie „Crestron UC-SB2-CAM Device“
oder „Crestron TSWx80 Device“ an (Kennung `ROOT\HIDCLASS\…`). Sie sind immer da, auch ohne angeschlossene Hardware,
und taugen nicht als Prüfung. Die echten Namen von Soundbar und Audio-Pod werden im Testraum ermittelt
(USB-Liste mit und ohne angeschlossene Soundbar vergleichen):
```powershell
Get-PnpDevice -PresentOnly | Where-Object InstanceId -like 'USB*' | Sort-Object Class | Format-Table Class, FriendlyName, InstanceId -AutoSize
```

Die Samsung-Displays hängen nicht im Netz. Der Agent liest sie über das HDMI-Kabel aus (Hersteller, Modell,
Seriennummer) und meldet eine Warnung, wenn weniger als `-ExpectedDisplays` (Standard 2) erkannt werden.
Ob ein Display gerade eingeschaltet ist, lässt sich so nicht sicher sagen: Im Standby melden viele Displays sich weiter.

Ob ein Meeting läuft, erkennt der Agent daran, dass Mikrofon oder Kamera gerade benutzt werden.
Das ist eine Näherung und wird im Testraum geprüft.

## Testraum: was zu prüfen ist

1. `tools/port-test.ps1` mit den IPs des Testraums auf dem Win11-Rechner laufen lassen.
2. **Crestron:** Port 443 zu Touchpanel und AirMedia muss offen sein. Im System das einheitliche Admin-Konto der Geräte hinterlegen.
3. **Samsung QM:** Mit dem Testlauf (`-DryRun`, siehe oben) prüfen, ob beide Displays unter `displays` mit Seriennummer erscheinen.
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
