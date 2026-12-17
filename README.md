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
| Crestron (CresNext-API) | Touchpanels TS-1070/TS-1080, AirMedia AM-3100/3200 | Der Agent im Raum findet die Geräte per Autodiscovery und fragt sie per HTTPS ab (Modell, Seriennummer, MAC, Firmware). Von Hand mit IP angelegte Geräte fragt der Server selbst ab |
| Teams-Rooms-PC (Agent) | CCC-110-T, CCC-120-T, UC-Engine | Agent meldet sich jede Minute, inkl. USB-Peripherie und der per HDMI angeschlossenen Displays |
| Samsung-Display (MDC) | Samsung-Displays **mit** Netzwerkanschluss | TCP 1515: Ein/Aus, Seriennummer, Firmware, Modell, Temperatur. Bei euch derzeit nicht genutzt |
| Nur Ping | alles andere im Netz | Erreichbarkeit |
| Nur Inventar | Zubehör ohne Netz, z. B. AM-TX3-100 | keine Abfrage |

## Netzwerk: eine Verbindung pro Raum

Die Räume liegen an mehreren Standorten in verschiedenen Subnetzen (z. B. 10.7.154.x, 10.43.141.x), und die
Geräte haben keine festen IP-Adressen. Deshalb fragt der Server die Geräte nicht selbst ab, sondern der Agent
auf dem Teams-Rooms-PC erledigt das in seinem Raum und meldet alles an den Server:

```
Touchpanel, AirMedia ──(Autodiscovery UDP 41794, CresNext HTTPS, im selben Subnetz)──> Agent auf dem PC
Agent auf dem PC ──(HTTP 80, später HTTPS)──> Win11-Rechner ──(VirtualBox NAT)──> VM mit dem Server
```

- Über Netzgrenzen läuft nur **PC → Server, TCP 80** (HTTP, unverschlüsselt; siehe „Bekannte Grenzen“). Pro Standort braucht es dafür eine Firewall-Freigabe
  von den Konferenz-Subnetzen zum Win11-Rechner.
- Der Win11-Rechner braucht eine Adresse, die sich nicht ändert: DHCP-Reservierung und am besten ein DNS-Name.
  Den tragen die Agents als `-ServerUrl` ein.
- Die VM hängt per **NAT** am Win11-Rechner und braucht keine eigene Freigabe im Netz (NAC).

## Installation auf der VirtualBox-VM

1. **VM anlegen** auf dem Win11-Rechner: Ubuntu Server 24.04, 4 vCPU, 8–16 GB RAM, 100 GB Platte.
   Netzwerk: Adapter 1 an **NAT**, unter Erweitert → Port-Weiterleitung eine Regel TCP, Host-Port 80, Gast-Port 80
   (IP-Felder leer lassen). Auf dem Win11-Rechner Port 80 eingehend freigeben (PowerShell als Administrator):
   ```powershell
   New-NetFirewallRule -DisplayName 'Crestron OnPrem' -Direction Inbound -Protocol TCP -LocalPort 80 -Action Allow
   ```
   Auf Rechnern, deren Firewall per Gruppenrichtlinie verwaltet wird, wirken lokale Regeln oft nicht
   (`Get-NetFirewallProfile -PolicyStore ActiveStore` zeigt `AllowLocalFirewallRules`). Dann muss die Freigabe
   über die Gruppenrichtlinie kommen.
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
   nano .env    # DB_PASSWORD, APP_SECRET (openssl rand -hex 32), ADMIN_PASSWORD, AGENT_ENROLL_KEY
                # und das Crestron-Admin-Konto setzen
   ```
4. **Starten:**
   ```bash
   docker compose up -d --build
   ```
   Danach im Browser `http://<Win11-Rechner>` öffnen und mit `ADMIN_USERNAME`/`ADMIN_PASSWORD` anmelden.
   Unter „Benutzer“ das zweite Konto anlegen. Der Dienst läuft auf Port 80; ein anderer Port lässt sich
   mit `HTTP_PORT` in `.env` einstellen. Ist auf der VM die Firewall aktiv: `sudo ufw allow 80/tcp`.
5. **Updates:** `git pull && docker compose up -d --build`

## Betrieb

### Win11-Rechner als Host

- Energiesparmodus und Ruhezustand auf „Nie“. Unter Windows Update die Nutzungszeit setzen, damit Neustarts
  nachts passieren.
- **VM startet und stoppt mit Windows:** auf dem Win11-Rechner als Administrator, angemeldet als der Benutzer,
  dem die VM gehört:
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\tools\host-vm-autostart.ps1 -VmName <Name der VM>
  ```
  Das legt zwei geplante Aufgaben an: **CrestronOnPrem-VM-Start** startet die VM eine Minute nach dem Hochfahren
  ohne Fenster, **CrestronOnPrem-VM-Stop** fährt sie sauber herunter, sobald Windows neu startet oder
  ausgeschaltet wird. Das Passwort des Kontos wird einmal abgefragt und in der Aufgabenplanung gespeichert
  (bei Passwortänderung das Skript erneut ausführen). In der VM starten die Container danach von selbst.

### Datensicherung

`deploy/backup.sh` sichert die Datenbank (`pg_dump`) und die `.env` nach `BACKUP_DIR` und löscht
Sicherungen, die älter als `BACKUP_KEEP_DAYS` sind. Täglich um 02:30 per Cron einrichten:
```bash
./deploy/install-backup.sh
./deploy/backup.sh          # einmal von Hand testen
```
Ziel sollte ein Netzlaufwerk sein, damit die Sicherung einen Ausfall des Win11-Rechners übersteht, z. B.:
```bash
sudo apt install -y cifs-utils
sudo mkdir -p /mnt/backup
printf 'username=<Dienstkonto>\npassword=<Passwort>\ndomain=<DOMÄNE>\n' | sudo tee /root/.smb-backup >/dev/null
sudo chmod 600 /root/.smb-backup
echo '//<Server>/<Freigabe>/crestron /mnt/backup cifs credentials=/root/.smb-backup,uid=1000,gid=1000,file_mode=0600,dir_mode=0700,_netdev 0 0' | sudo tee -a /etc/fstab
sudo mount -a
```
Die `.env`-Sicherung enthält alle Passwörter und Schlüssel: Das Netzlaufwerk darf nur für Admins lesbar sein.
Wiederherstellen: `./deploy/restore.sh /mnt/backup/crestron-<Datum>.dump`. Den Ablauf einmal testen,
z. B. auf einer zweiten VM.

## Alarme

Nach jedem Durchlauf (jede Minute) prüft der Server pro Raum: Gerät offline (z. B. Agent meldet sich nicht),
Teams-Rooms-App läuft nicht, Gerät fehlt (Kamera, Mikrofon, Lautsprecher, Displays, Touchpanel, AirMedia).
Besteht ein Problem länger als `ALERT_DELAY` (Standard 5 Minuten), wird ein **Alarm** ausgelöst. Kurze Aussetzer
bleiben stumm. Wenig Speicher löst keinen Alarm aus, Räume ohne Zuordnung („Ohne Raum“) werden nicht gemeldet.

- Offene Alarme stehen als rote Kästen oben in der **Übersicht**, unter **Alarme** zusätzlich der Verlauf
  (ausgelöst, geändert, behoben, quittiert). Das Menü zeigt die Zahl der unquittierten Alarme.
- **Quittieren** heißt: gesehen, jemand kümmert sich. Der Kasten wird gelb, der Ton hört auf. Kommt im selben Raum
  ein neues Problem dazu, ist der Alarm wieder unquittiert.
- Bei einem neuen Alarm spielt die Seite einen Ton, danach alle 5 Minuten, solange etwas unquittiert ist.
  Browser spielen Töne erst nach einem Klick ab: einmal auf „Ton für Alarme einschalten“ klicken.

### Wandanzeige

Für den Monitor im Büro gibt es eine dunkle Vollbildansicht ohne Menü und ohne Anmeldung, nur lesend. Sie zeigt
oben die Kennzahlen (Räume überwacht, Meeting läuft, Störungen jetzt, behoben heute/Woche, Verfügbarkeit der Woche
mit durchschnittlicher Behebungszeit, Auslastung, Meetings der Woche), darunter alle Räume als Kacheln nach Standort
(grün frei, blau Meeting, gelb Warnung, rot offline, roter Rahmen = offener Alarm) und rechts die aktuellen
Störungen, die fünf meistgenutzten Räume der Woche und ein Wochendiagramm mit Meetings und Störungen je Tag.
Auslastung = Anteil der Arbeitszeit (`WORK_DAYS` 1–5 = Mo–Fr, `WORK_START`–`WORK_END`, Standard 7–18 Uhr), in der
in den Räumen ein Meeting lief. Verfügbarkeit = Anteil der Zeit seit Montag
0 Uhr, in der für die Räume kein Alarm bestand (`TIMEZONE`, Standard Europe/Berlin).

1. In `.env` `KIOSK_KEY=<zufälliger Wert>` setzen (`openssl rand -hex 16`), `docker compose up -d`.
2. Auf dem Win11-Rechner Edge im Vollbild starten, mit Ton ohne Klick:
   ```
   "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --kiosk "http://localhost/#/wall?key=<KIOSK_KEY>" --edge-kiosk-type=fullscreen --autoplay-policy=no-user-gesture-required --no-first-run
   ```
   Als Verknüpfung in `shell:startup` ablegen, dann startet die Anzeige nach der Anmeldung von selbst.
   Beenden mit Alt+F4.

Der Schlüssel erlaubt nur das Lesen von Übersicht und Alarmen; Quittieren und alles andere braucht eine Anmeldung.

### Optional: Teams-Kanal

Ist ein Teams-Workflow freigegeben, gehen dieselben Meldungen zusätzlich als Karte in einen Kanal:
im Kanal → `…` → **Workflows** → „Beim Empfang einer Webhookanfrage in einem Kanal posten“ → Adresse kopieren,
in `.env` `TEAMS_WEBHOOK_URL='<Adresse>'` und `PUBLIC_URL=http://<Win11-Rechner>` setzen (ggf. `HTTPS_PROXY`),
`docker compose up -d`, dann unter **Alarme** „Testnachricht senden“. Der Workflow gehört dem Konto, das ihn
anlegt; am besten ein Funktionskonto. Ist Teams nicht erreichbar, wird die Nachricht im nächsten Durchlauf wiederholt.

## Agent auf den Teams-Rooms-PCs

1. Im Webinterface das Gerät vom Typ „Teams-Rooms-PC (Agent)“ anlegen und auf der Geräteseite
   **Agent-Schlüssel erzeugen**. Der Schlüssel wird nur einmal angezeigt.
2. Den Ordner `agent/` auf den PC kopieren und in einer PowerShell als Administrator ausführen:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install-agent.ps1 -ServerUrl http://<Win11-Rechner> -EnrollKey <AGENT_ENROLL_KEY>
   ```
   Mit dem gemeinsamen Registrierungsschlüssel (`AGENT_ENROLL_KEY` in `.env`) meldet sich der Agent beim ersten
   Lauf selbst an: Der Server legt den PC mit seinem Hostnamen an (oder erkennt ihn wieder) und gibt ihm einen
   eigenen Schlüssel. Neue PCs erscheinen unter Geräte → **Ohne Raum** und werden dort einem Raum zugeordnet.
   Wird ein PC im Webinterface gelöscht, meldet er sich beim nächsten Lauf neu an.
   Statt `-EnrollKey` geht weiterhin `-Token <Schlüssel>` mit einem Schlüssel, der auf der Geräteseite erzeugt wurde.

   Das Skript kopiert den Agent nach `C:\ProgramData\CrestronOnPrem` (nur SYSTEM und Administratoren
   dürfen den Ordner lesen, weil der Schlüssel darin liegt) und richtet die geplante Aufgabe
   **CrestronOnPrem-Agent** ein. Sie startet den Agent jede Minute unter dem Konto SYSTEM; zu sehen in
   der Aufgabenplanung (`taskschd.msc`). Erneutes Ausführen aktualisiert Agent, Konfiguration und Aufgabe.

   **Rollout auf viele PCs:** Den Ordner `agent/` auf eine Freigabe legen und den obigen Befehl per
   Softwareverteilung oder als Startskript per Gruppenrichtlinie (läuft als SYSTEM) ausführen lassen.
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
   `Test-NetConnection <Win11-Rechner> -Port 80`.

Einstellungen stehen in `C:\ProgramData\CrestronOnPrem\agent-config.json` und werden bei jedem Lauf neu gelesen:

| Wert | Bedeutung |
| --- | --- |
| `ServerUrl` | Adresse des Win11-Rechners mit dem Server, am besten sein DNS-Name |
| `Token` | Agent-Schlüssel aus dem Webinterface |
| `ExpectedPeripherals` | Namensteile, die im Windows-Gerätenamen eines angeschlossenen Geräts vorkommen müssen; fehlt eines, meldet der Agent `MISSING`. Vorerst leer lassen, siehe unten |
| `ExpectAudioVideo` | `true` (Standard): Warnung „Kamera/Mikrofon/Lautsprecher nicht verfügbar“, wenn Windows keins davon findet. Gezählt werden USB-Kameras und Audiogeräte ohne HDMI-Ausgänge. Abschalten mit `install-agent.ps1 -NoAudioVideoCheck` |
| `ExpectedDisplays` | erwartete Anzahl Displays (Standard 2), virtuelle Bildschirme wie „CrestVirtual“ zählen nicht; `0` schaltet die Prüfung ab, z. B. für Tests am Arbeitsplatz |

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

### Touchpanel und AirMedia

Bei jedem Lauf sucht der Agent per Crestron-Autodiscovery (UDP 41794) nach Crestron-Geräten in seinem Subnetz.
Das Admin-Konto dafür holt er sich vom Server (`CRESTRON_USERNAME`/`CRESTRON_PASSWORD` in `.env`), es liegt
nicht auf den PCs. Wiedererkannt werden die Geräte an MAC-Adresse und Seriennummer; die IP wird nur mitgeschrieben.

Liegen mehrere Räume im selben Subnetz, findet jeder Agent auch die Geräte der Nachbarräume. Deshalb:

- Geräte mit einer Netzwerkverbindung zum PC (das Touchpanel des Raums) ordnet das System dem Raum des PCs zu.
- Andere neue Geräte (meist AirMedia) erscheinen unter Geräte → **Ohne Raum (neu gefunden)** und werden einmalig
  von Hand einem Raum zugeordnet. Danach bleiben sie zugeordnet, auch wenn sich die IP ändert.
- Per API fragt ein Agent nur die Geräte seines eigenen Raums ab. Findet er eines davon nicht mehr, gilt es als offline.

Ob ein Meeting läuft, liest der Agent aus dem Protokoll der Teams-Rooms-App
(`TeamsUWP_*.txt` unter `C:\Users\Skype\AppData\Local\Packages\Microsoft.SkypeRoomSystem_8wekyb3d8bbwe\LocalState\Tracing`):
Die App schreibt jeden Wechsel als `TeamsCallState updated to InACall` bzw. `PostCall`/`Idle`. Der Agent meldet alle
Wechsel seit seinem letzten Lauf mit Uhrzeit, damit auch kurze Meetings in die Auswertung eingehen.

Kamera, Mikrofon und Lautsprecher bewertet der Server nach der Hardware-Prüfung der Teams-Rooms-App
(Ereignisprotokoll „Skype Room System“, `HardwareCheck`). Gibt es die nicht, zählt der Agent selbst die Geräte in Windows.

## Testraum: was zu prüfen ist

1. Vom Teams-Rooms-PC aus: `Test-NetConnection <Win11-Rechner> -Port 80` muss `True` liefern.
2. **Crestron:** Admin-Konto in `.env` eintragen und den Server neu starten (`docker compose up -d`).
   Im Testlauf (`-DryRun`) müssen Touchpanel und AirMedia unter `crestron_devices` erscheinen, mit
   `api_ok: true` für die Geräte des Raums. Prüfen, ob das Touchpanel `paired: true` hat.
   Erscheint nichts, blockt evtl. die Windows-Firewall des PCs die Antworten der Autodiscovery (UDP 41794).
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

- Tabellen werden beim Start angelegt; für spätere Änderungen am Datenmodell kommen Migrationen (Alembic) dazu.
- Firmware-Updates und Konfiguration der Geräte sind noch nicht enthalten.
- Die Verbindung läuft per HTTP und ist nicht verschlüsselt. Wer im Netz mitlesen kann, sieht Anmeldedaten
  des Webinterfaces, die Agent-Schlüssel und das Crestron-Admin-Konto, das der Server an die Agents gibt.
