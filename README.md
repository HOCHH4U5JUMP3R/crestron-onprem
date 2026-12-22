# Crestron On-Premise

Selbst gehostetes Monitoring für Konferenzräume mit Microsoft Teams Rooms auf Crestron-Hardware. Es ersetzt die
wichtigsten Funktionen der XiO Cloud: Geräteverwaltung, Monitoring, Raumverwaltung, Inventar, Auswertung und
Alarme. Alle Daten bleiben im Unternehmensnetz.

![Übersicht im Webinterface](docs/images/uebersicht.png)

![Wandanzeige für den Bürobildschirm](docs/images/wandanzeige.png)

## Inhalt

- [Was das System kann](#was-das-system-kann)
- [So funktioniert es](#so-funktioniert-es)
- [Einrichtung des Servers](#einrichtung-des-servers)
- [Einrichtung der Teams-Rooms-PCs](#einrichtung-der-teams-rooms-pcs)
- [Konfiguration (.env)](#konfiguration-env)
- [Konfiguration des Agents](#konfiguration-des-agents)
- [Webinterface](#webinterface)
- [Betrieb](#betrieb)
- [Fehlersuche](#fehlersuche)
- [Bekannte Grenzen](#bekannte-grenzen)
- [Projektstruktur und Entwicklung](#projektstruktur-und-entwicklung)

## Was das System kann

- **Übersicht:** eine Zeile pro Raum mit Ampeln für PC, Touchpanel, AirMedia, Kamera, Mikrofon, Lautsprecher und
  Displays, dazu Meeting-Status, Laufzeit und freier Speicher des PCs
- **Raumseite:** alle Geräte eines Raums, aktuelle Probleme und die letzten Meetings
- **Inventar:** Modell, Seriennummer, MAC-Adresse und Firmware jedes Geräts, Änderungen werden protokolliert
- **Meeting-Erkennung:** über den Anrufstatus der Teams-Rooms-App, sekundengenau, auch für kurze Meetings
- **Alarme:** bei Ausfällen und fehlenden Geräten, mit Quittieren, Verlauf und Ton, optional zusätzlich in einen
  Teams-Kanal
- **Wandanzeige:** Vollbild-Dashboard für einen Bildschirm im Büro, ohne Anmeldung, nur lesend
- **Auswertung:** Verfügbarkeit, Auslastung und meistgenutzte Räume

## So funktioniert es

```
 Raum (beliebiges Subnetz)                         Server-PC (Windows 11)
┌──────────────────────────────────┐              ┌──────────────────────────────────┐
│ Touchpanel, AirMedia             │              │  VirtualBox-VM (Ubuntu, NAT)     │
│        ▲ Autodiscovery, CresNext │   HTTP 80    │  ┌────────────────────────────┐  │
│        │                         │ ───────────► │  │ Webinterface + API         │  │
│ Teams-Rooms-PC mit Agent         │              │  │ Datenbank (PostgreSQL)     │  │
│  Teams-Status, Kamera, Audio,    │              │  │ Überwachung und Alarme     │  │
│  Displays, Laufzeit, Speicher    │              │  └────────────────────────────┘  │
└──────────────────────────────────┘              └──────────────────────────────────┘
```

- Auf jedem **Teams-Rooms-PC** (CCC, UC-Engine) läuft ein PowerShell-Agent als geplante Aufgabe. Er meldet jede
  Minute den Zustand des PCs und der angeschlossenen Geräte an den Server.
- Der Agent findet **Touchpanel und AirMedia** selbst im Netz seines Raums und fragt sie über die lokale
  CresNext-API ab. Der Server muss die Raum-Netze deshalb nicht erreichen.
- Über Netzgrenzen läuft nur eine Verbindung: **vom PC zum Server, TCP 80**. Pro Standort genügt eine
  Firewall-Freigabe.
- Geräte werden an Seriennummer und MAC-Adresse erkannt. Wechselnde IP-Adressen sind kein Problem.
- Der **Server** läuft als Docker-Anwendung in einer VirtualBox-VM auf einem Windows-11-PC. Die VM hängt per NAT
  am PC und braucht keine eigene Netzwerkfreigabe.

## Einrichtung des Servers

### Voraussetzungen

- Windows-11-PC, der dauerhaft läuft, mit mindestens 4 Kernen, 16 GB RAM und 120 GB freiem Speicher
- VirtualBox und ein ISO-Abbild von Ubuntu Server 24.04 LTS
- Eine feste Adresse für den PC: DHCP-Reservierung, am besten mit DNS-Namen
- Firewall-Freigabe TCP 80 von den Netzen der Teams-Rooms-PCs und der Admin-Arbeitsplätze zum PC

### Schritt 1: Windows-PC vorbereiten

1. Energieoptionen: Energiesparmodus und Ruhezustand auf „Nie“.
2. Windows Update: Nutzungszeit so einstellen, dass Neustarts nachts passieren.
3. Port 80 in der Windows-Firewall freigeben (PowerShell als Administrator):
   ```powershell
   New-NetFirewallRule -DisplayName 'Crestron OnPrem' -Direction Inbound -Protocol TCP -LocalPort 80 -Action Allow
   ```
   Wird die Firewall per Gruppenrichtlinie verwaltet, wirken lokale Regeln oft nicht. Dann muss die Freigabe über
   die Gruppenrichtlinie kommen.

### Schritt 2: VM anlegen

1. In VirtualBox eine neue VM anlegen: Ubuntu Server 24.04, 4 CPUs (nicht mehr als echte Kerne), 8–16 GB RAM,
   100 GB Festplatte.
2. Unter **System → Beschleunigung** Paravirtualisierung auf **KVM** stellen.
3. Unter **Netzwerk → Adapter 1**: angeschlossen an **NAT**. Unter **Erweitert → Port-Weiterleitung** eine Regel
   anlegen: Protokoll TCP, Host-Port 80, Gast-Port 80, IP-Felder leer.
4. Ubuntu Server installieren, dabei **OpenSSH-Server** auswählen.

Meldet die VM „soft lockup“ oder läuft sie sehr langsam (grüne Schildkröte unten im VM-Fenster), nutzt Windows
selbst einen Hypervisor (Kernisolierung, Hyper-V). Dann entweder die Speicherintegrität unter Windows-Sicherheit →
Gerätesicherheit → Kernisolierung abschalten oder die VM in Hyper-V statt VirtualBox betreiben.

### Schritt 3: Docker installieren

In der VM:

```bash
sudo apt update && sudo apt install -y docker.io docker-compose-v2 git
sudo usermod -aG docker $USER
newgrp docker
docker ps
```

`docker ps` muss eine leere Tabelle zeigen, keinen Fehler.

### Schritt 4: Server installieren

```bash
git clone https://github.com/HOCHH4U5JUMP3R/crestron-onprem.git
cd crestron-onprem
cp .env.example .env
nano .env
```

In der `.env` mindestens diese Werte setzen (alle Werte erklärt unter [Konfiguration (.env)](#konfiguration-env)):

| Wert | Inhalt |
| --- | --- |
| `DB_PASSWORD` | beliebiges langes Passwort |
| `APP_SECRET` | Ausgabe von `openssl rand -hex 32` |
| `ADMIN_PASSWORD` | Passwort für den ersten Administrator |
| `AGENT_ENROLL_KEY` (Web) | Ausgabe von `openssl rand -hex 24` |
| `CRESTRON_USERNAME`, `CRESTRON_PASSWORD` | das einheitliche Admin-Konto der Crestron-Geräte |
| `KIOSK_KEY` (Web) | Ausgabe von `openssl rand -hex 16`, für die Wandanzeige |

Dann starten:

```bash
docker compose up -d --build
docker compose ps
```

Beide Container (`app` und `db`) müssen den Status `running` bzw. `healthy` haben.

### Schritt 5: Erste Anmeldung

1. Im Browser `http://<server>` öffnen. `<server>` ist der DNS-Name oder die Adresse des Windows-PCs.
2. Mit `ADMIN_USERNAME` und `ADMIN_PASSWORD` anmelden.
3. Unter **Benutzer** das Konto für die zweite Person anlegen.
4. Unter **Einstellungen** die Crestron-Zugangsdaten prüfen (siehe [Einstellungen im Webinterface](#einstellungen-im-webinterface)).
5. Unter **Räume** mit **+ Standort** beginnen, dann im Standort über **Hinzufügen** Gebäude, Etagen und Räume
   anlegen. Mehrere Namen auf einmal: einen pro Zeile eintragen. Bei Räumen gibt es zusätzlich die Felder
   **Meetingraum** (Name in Outlook/Teams) und **Outlook-Ressource** (E-Mail-Adresse des Raumpostfachs).
   Bleiben sie leer, trägt der Agent das Ressourcenkonto der Teams-Rooms-App selbst ein, sobald der PC dem Raum
   zugeordnet ist. Von Hand eingetragene Werte überschreibt er nicht.

### Schritt 6: VM-Autostart einrichten

Auf dem Windows-PC, angemeldet als der Benutzer, dem die VM gehört, in einer PowerShell als Administrator:

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\host-vm-autostart.ps1 -VmName <Name der VM>
```

Das legt zwei geplante Aufgaben an:
- **CrestronOnPrem-VM-Start** startet die VM eine Minute nach dem Hochfahren ohne Fenster.
- **CrestronOnPrem-VM-Stop** fährt die VM sauber herunter, sobald Windows neu startet oder ausgeschaltet wird.

Das Passwort des Kontos wird einmal abgefragt. Nach einer Passwortänderung das Skript erneut ausführen.

### Schritt 7: Datensicherung einrichten

1. Ein Netzlaufwerk für die Sicherungen einbinden, das nur Admins lesen dürfen:
   ```bash
   sudo apt install -y cifs-utils
   sudo mkdir -p /mnt/backup
   printf 'username=<Dienstkonto>\npassword=<Passwort>\ndomain=<Domäne>\n' | sudo tee /root/.smb-backup >/dev/null
   sudo chmod 600 /root/.smb-backup
   echo '//<Dateiserver>/<Freigabe> /mnt/backup cifs credentials=/root/.smb-backup,uid=1000,gid=1000,file_mode=0600,dir_mode=0700,_netdev 0 0' | sudo tee -a /etc/fstab
   sudo mount -a
   ```
2. Tägliche Sicherung um 02:30 einrichten und einmal testen:
   ```bash
   ./deploy/install-backup.sh
   ./deploy/backup.sh
   ```

### Schritt 8: Wandanzeige einrichten

Auf dem Windows-PC eine Verknüpfung mit diesem Ziel anlegen und in den Autostart-Ordner (`shell:startup`) legen:

```
"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --kiosk "http://localhost/#/wall?key=<Schlüssel>" --edge-kiosk-type=fullscreen --autoplay-policy=no-user-gesture-required --no-first-run
```

Den Schlüssel erzeugst und kopierst du unter **Einstellungen → Wandanzeige**. Edge startet dann nach jeder Anmeldung im Vollbild mit der Wandanzeige. `--autoplay-policy` erlaubt den Alarmton
ohne vorherigen Klick. Beenden mit Alt+F4.

Soll ein Bildschirm nur einen Standort zeigen, dort unter **Einstellungen → Wandanzeige** den Standort wählen und
die erzeugte Adresse nehmen; sie endet dann auf `&standort=<Nummer>`. So kann an jedem Standort ein eigener
Bildschirm laufen.

## Einrichtung der Teams-Rooms-PCs

### Voraussetzungen

- Teams-Rooms-PC (Crestron CCC oder UC-Engine) mit Windows 11 IoT
- Der PC erreicht den Server auf TCP 80. Prüfen mit:
  ```powershell
  Test-NetConnection <server> -Port 80
  ```
  `TcpTestSucceeded : True` ist nötig.
- Touchpanel und AirMedia haben das einheitliche Admin-Konto, das in der `.env` hinterlegt ist.

### Schritt 1: Agent installieren

1. Den Ordner `agent/` aus dem Repository auf den PC kopieren.
2. Am PC als Administrator anmelden (Teams Rooms: Einstellungen → Windows-Einstellungen → Admin-Anmeldung) und
   eine PowerShell als Administrator öffnen.
3. Im Ordner `agent` ausführen:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install-agent.ps1 -ServerUrl http://<server> -EnrollKey <AGENT_ENROLL_KEY>
   ```

Das Skript
- kopiert den Agent nach `C:\ProgramData\CrestronOnPrem` (lesbar nur für SYSTEM und Administratoren),
- schreibt die Konfiguration nach `agent-config.json`,
- richtet die geplante Aufgabe **CrestronOnPrem-Agent** ein, die den Agent jede Minute als SYSTEM startet.

Beim ersten Lauf meldet sich der Agent mit dem Registrierungsschlüssel beim Server an. Der Server legt den PC mit
seinem Hostnamen an und gibt ihm einen eigenen Schlüssel. Dieser Schlüssel gehört nur zu diesem PC: Meldet sich
ein anderer Rechner damit, lehnt der Server das ab. Deshalb immer mit `-EnrollKey` installieren und nie die
`agent-config.json` eines anderen PCs kopieren. Erneutes Ausführen des Skripts aktualisiert Agent,
Konfiguration und Aufgabe; der PC wird dabei am Hostnamen wiedererkannt.

### Schritt 2: Installation prüfen

1. Testlauf ohne Senden:
   ```powershell
   powershell -ExecutionPolicy Bypass -File C:\ProgramData\CrestronOnPrem\mtr-agent.ps1 -DryRun
   ```
   Die Ausgabe zeigt alles, was der Agent melden würde. `errors` sollte leer sein.
2. Nach etwa einer Minute prüfen, ob die geplante Aufgabe erfolgreich läuft:
   ```powershell
   Get-ScheduledTaskInfo -TaskName 'CrestronOnPrem-Agent' | Format-List LastRunTime, LastTaskResult
   ```
   `0` heißt erfolgreich, `267009` heißt „läuft gerade“.
3. Admin-Anmeldung am PC beenden, damit die Teams-Rooms-App wieder startet.

### Schritt 3: Raum zuordnen

Im Webinterface unter **Geräte**, Filter **Ohne Raum (neu gefunden)**:
1. Den neuen PC öffnen, **Bearbeiten**, Raum auswählen, speichern.
2. Das Touchpanel ordnet das System danach automatisch demselben Raum zu, weil es mit dem PC verbunden ist.
3. AirMedia-Geräte haben keine Verbindung zum PC und werden deshalb nicht automatisch zugeordnet. Auf der
   **Raumseite** stehen sie unter „Im Netz dieses Raums gefunden, noch ohne Raum“ mit dem Knopf **Diesem Raum
   zuordnen**. Findet auch ein anderer Raum dasselbe Gerät (gemeinsames Netz), steht er daneben; dann am Hostnamen
   oder Aufkleber prüfen. Einmal zugeordnet, erkennt das System das Gerät an der MAC-Adresse wieder.
   Steht die AirMedia in einem anderen Netz als der PC, findet der Agent sie nicht; dann unter **Geräte** von Hand
   anlegen (Typ Crestron, IP-Adresse oder Hostname).

### Rollout auf viele PCs

Den Ordner `agent/` auf eine Freigabe legen und den Befehl aus Schritt 1 per Softwareverteilung oder als
Computer-Startskript per Gruppenrichtlinie ausführen lassen (läuft als SYSTEM). Durch den gemeinsamen
Registrierungsschlüssel ist nichts pro PC vorzubereiten. Neue PCs erscheinen unter „Ohne Raum“.

### Agent aktualisieren

Neue Version des Ordners `agent/` auf den PC kopieren und `install-agent.ps1` mit denselben Parametern erneut
ausführen.

### Agent entfernen

```powershell
Unregister-ScheduledTask -TaskName 'CrestronOnPrem-Agent' -Confirm:$false
Remove-Item -Recurse -Force C:\ProgramData\CrestronOnPrem
```

Danach den PC im Webinterface löschen.

## Konfiguration (.env)

Die Datei `.env` liegt im Projektordner auf der VM. Nach jeder Änderung übernehmen mit `docker compose up -d`.

Die mit **(Web)** markierten Werte sind nur Startwerte: Sie lassen sich unter **Einstellungen** im Webinterface
ändern, und der Wert aus dem Webinterface hat Vorrang. Für den Alltag muss also niemand auf den Server.
**Auf .env zurücksetzen** in der jeweiligen Karte holt wieder den Wert aus der Datei.

**Wichtig:** Enthält ein Wert ein `$`, muss er in einfache Anführungszeichen, z. B. `CRESTRON_PASSWORD='Ab$12'`.
Sonst liest Docker Compose das `$` als Variable und schneidet den Wert ab.

### Pflichtwerte

| Variable | Bedeutung | Standard |
| --- | --- | --- |
| `DB_PASSWORD` | Passwort der Datenbank. Wird beim ersten Start gesetzt, danach nicht mehr ändern. | – |
| `APP_SECRET` | Geheimer Schlüssel für Anmelde-Cookies und die Verschlüsselung gespeicherter Geräte-Passwörter, mindestens 32 Zeichen. Wird er geändert, sind alle angemeldet abgemeldet und gespeicherte Geräte-Passwörter müssen neu eingegeben werden. | – |
| `ADMIN_USERNAME` | Name des ersten Administrators. Wird nur beim allerersten Start angelegt. | `admin` |
| `ADMIN_PASSWORD` | Passwort des ersten Administrators. Wird nur beim allerersten Start verwendet; danach im Webinterface ändern. | – |

### Agents und Crestron-Geräte

| Variable | Bedeutung | Standard |
| --- | --- | --- |
| `AGENT_ENROLL_KEY` | Gemeinsamer Registrierungsschlüssel. Agents melden sich damit selbst an und bekommen einen eigenen Schlüssel. Leer = Selbstanmeldung aus; dann braucht jeder PC einen Schlüssel, der auf seiner Geräteseite erzeugt wird. | leer |
| `CRESTRON_USERNAME` | Admin-Konto der Crestron-Geräte. Wird beim ersten Start als Profil „Standard“ übernommen; danach werden Zugangsdaten nur noch unter **Einstellungen → Crestron-Zugangsdaten** gepflegt. | leer |
| `CRESTRON_PASSWORD` | Passwort dazu | leer |
| `CRESNEXT_VERIFY_TLS` | Zertifikate der Crestron-Geräte prüfen. Die Geräte nutzen meist selbstsignierte Zertifikate, daher `false`. | `false` |
| `AGENT_TIMEOUT` (Web) | Sekunden ohne Meldung, nach denen ein Teams-Rooms-PC als offline gilt | `300` |
| `COLLECTOR_INTERVAL` | Sekunden zwischen zwei Prüfdurchläufen des Servers (Überwachung, Alarme) | `60` |

### Webinterface und Wandanzeige

| Variable | Bedeutung | Standard |
| --- | --- | --- |
| `HTTP_PORT` | Port des Webinterfaces und der Agent-Schnittstelle in der VM. Bei Änderung auch die Port-Weiterleitung in VirtualBox anpassen. | `80` |
| `KIOSK_KEY` | Schlüssel für die Wandanzeige (`/#/wall?key=<KIOSK_KEY>`). Erlaubt nur das Lesen von Übersicht und Alarmen. Leer = Wandanzeige aus. | leer |
| `PUBLIC_URL` (Web) | Adresse des Webinterfaces, z. B. `http://<server>`. Wird für den Link „Raum öffnen“ in Teams-Nachrichten gebraucht. | leer |

### Auswertung

| Variable | Bedeutung | Standard |
| --- | --- | --- |
| `TIMEZONE` (Web) | Zeitzone für Tages- und Wochengrenzen | `Europe/Berlin` |
| `WORK_START` (Web) | Beginn der Arbeitszeit für die Auslastung, volle Stunde 0–23 | `7` |
| `WORK_END` (Web) | Ende der Arbeitszeit, volle Stunde 1–24, größer als `WORK_START` | `18` |
| `WORK_DAYS` (Web) | Arbeitstage als Zahlen, mit Komma getrennt: 1 = Montag … 7 = Sonntag | `1,2,3,4,5` |

### Alarme

| Variable | Bedeutung | Standard |
| --- | --- | --- |
| `ALERT_DELAY` (Web) | Sekunden, die ein Problem bestehen muss, bevor ein Alarm ausgelöst wird. Verhindert Alarme bei kurzen Aussetzern. | `300` |
| `TEAMS_WEBHOOK_URL` (Web) | Optional: Webhook-Adresse eines Teams-Workflows. Alarme gehen dann zusätzlich als Karte in den Kanal. In einfache Anführungszeichen setzen. | leer |
| `HTTPS_PROXY` | Optional: Proxy, falls der Server nur darüber ins Internet kommt (nur für Teams nötig), z. B. `http://<proxy>:<port>` | leer |

### Datensicherung

| Variable | Bedeutung | Standard |
| --- | --- | --- |
| `BACKUP_DIR` | Zielordner für `deploy/backup.sh` | `/mnt/backup` |
| `BACKUP_KEEP_DAYS` | Sicherungen, die älter sind, werden gelöscht | `14` |

## Konfiguration des Agents

### Parameter von install-agent.ps1

| Parameter | Bedeutung | Standard |
| --- | --- | --- |
| `-ServerUrl` | Adresse des Servers, z. B. `http://<server>` (Pflicht) | – |
| `-EnrollKey` | Gemeinsamer Registrierungsschlüssel (`AGENT_ENROLL_KEY`) | – |
| `-Token` | Alternativ zu `-EnrollKey`: Schlüssel, der auf der Geräteseite im Webinterface erzeugt wurde | – |
| `-ExpectedDisplays` | Erwartete Anzahl Displays am PC. `0` schaltet die Prüfung ab, z. B. für Tests am Arbeitsplatz. | `2` |
| `-NoAudioVideoCheck` | Keine Warnung, wenn Kamera, Mikrofon oder Lautsprecher fehlen (Räume ohne diese Geräte) | aus |
| `-ExpectedPeripherals` | Namensteile von USB-Geräten, die vorhanden sein müssen, z. B. `"SB1"`. Siehe Hinweis unten. | leer |
| `-InstallDir` | Installationsordner | `C:\ProgramData\CrestronOnPrem` |

### agent-config.json

Die Werte liegen nach der Installation in `C:\ProgramData\CrestronOnPrem\agent-config.json` und können dort direkt
geändert werden. Der Agent liest die Datei bei jedem Lauf neu.

| Wert | Bedeutung |
| --- | --- |
| `ServerUrl` | Adresse des Servers |
| `EnrollKey` | Registrierungsschlüssel |
| `Token` | Eigener Schlüssel des PCs. Wird bei der Anmeldung automatisch eingetragen; leeren, um sich neu anzumelden. |
| `ExpectedDisplays` | Erwartete Anzahl Displays |
| `ExpectAudioVideo` | `true`: Kamera, Mikrofon und Lautsprecher werden geprüft |
| `ExpectedPeripherals` | Liste von Namensteilen erwarteter USB-Geräte |

**Hinweis zu `ExpectedPeripherals`:** Die Crestron-Treiber legen virtuelle Geräte an, etwa „Crestron UC-SB2-CAM
Device“. Sie sind immer vorhanden, auch ohne angeschlossene Hardware, und eignen sich nicht als Prüfung. Kamera,
Mikrofon und Lautsprecher prüft das System ohnehin über die Hardware-Prüfung der Teams-Rooms-App.

### Was der Agent erfasst

| Bereich | Quelle |
| --- | --- |
| PC: Hostname, Seriennummer, MAC, IP, Windows-Version, Laufzeit, freier Speicher, ausstehender Neustart | Windows |
| Teams-Rooms-App läuft, App-Version | Prozessliste |
| Ressourcenkonto des Raums (E-Mail, Anzeigename) | Ereignisprotokoll „Skype Room System“ (Heartbeat) |
| Meeting läuft (Beginn und Ende) | Protokoll der Teams-Rooms-App (`TeamsCallState`) |
| Kamera, Mikrofon, Lautsprecher | Hardware-Prüfung der Teams-Rooms-App im Ereignisprotokoll „Skype Room System“ |
| Displays: Hersteller, Modell, Seriennummer | Windows über HDMI (EDID) |
| Touchpanel, AirMedia: Modell, Seriennummer, MAC, Firmware | Crestron-Autodiscovery (UDP 41794) und CresNext-API |

## Webinterface

| Seite | Inhalt |
| --- | --- |
| *(oben rechts)* | **Standortauswahl** auf Übersicht, Alarme und Auswertung: alle Standorte oder ein Standort, Gebäude oder eine Etage. Die Wahl gilt für alle drei Seiten und bleibt im Browser gespeichert. Die Zahl am Menüpunkt Alarme zählt immer alle Standorte. |
| **Übersicht** | Offene Alarme und alle Räume mit Ampeln. Klick auf einen Raum öffnet die Raumseite. |
| **Alarme** | Offene Alarme zum Quittieren und der Verlauf |
| **Räume** | Baum aus Standort, Gebäude, Etage und Raum mit Suche und Status; rechts Bearbeiten, Verschieben, mehrere Räume auf einmal anlegen, Zugangsdaten zuweisen |
| **Geräte** | Alle Geräte, Filter nach Raum und „Ohne Raum (neu gefunden)“ |
| **Inventar** | Seriennummern, MAC-Adressen und Firmware, mit Export |
| **Auswertung** | Verfügbarkeit und Meetingzeit je Raum |
| **Benutzer** | Konten für das Webinterface |
| **Einstellungen** | Crestron-Zugangsdaten, Registrierungsschlüssel, Wandanzeige, Alarme, Arbeitszeit |

![Raumseite](docs/images/raumseite.png)

![Räume](docs/images/raeume.png)

### Einstellungen im Webinterface

![Einstellungen](docs/images/einstellungen.png)

**Crestron-Zugangsdaten mit unterschiedlichen Passwörtern.** Zugangsdaten sind Profile (Name, Benutzer, Passwort).
Das Passwort wird verschlüsselt gespeichert und nie wieder angezeigt. So wird entschieden, welches Profil ein
Gerät bekommt, die erste Stufe, die etwas festlegt, gewinnt:

1. Eigene Zugangsdaten auf der Geräteseite (für einzelne Ausreißer)
2. Profil am Raum
3. Profil an Etage, Gebäude oder Standort (vererbt sich nach unten)
4. Das Standardprofil

Ein Profil weist du unter **Räume** im Feld **Crestron-Zugangsdaten** zu. Unter dem Feld steht, welches Profil
tatsächlich gilt und woher es kommt. Die Agents holen sich die Zugangsdaten bei jeder Meldung, Änderungen wirken
also innerhalb von etwa einer Minute, ohne dass auf den PCs etwas passieren muss.

### Alarme

Ein Alarm entsteht, wenn in einem Raum eines dieser Probleme länger als `ALERT_DELAY` besteht:
- ein Gerät ist offline, z. B. weil der Agent sich nicht mehr meldet,
- die Teams-Rooms-App läuft nicht,
- ein Gerät fehlt: Kamera, Mikrofon, Lautsprecher, Displays, Touchpanel oder AirMedia.

Wenig Speicher löst keinen Alarm aus. Räume ohne zugeordnete Geräte werden nicht gemeldet.

- **Quittieren** heißt „gesehen, jemand kümmert sich“: Der Alarm wird gelb und der Ton hört auf. Kommt im selben
  Raum ein neues Problem hinzu, wird er wieder rot.
- Behobene Alarme verschwinden von selbst und bleiben im Verlauf.
- Bei einem neuen Alarm spielt das Webinterface einen Ton, danach alle 5 Minuten, solange etwas unquittiert ist.
  Browser spielen Töne erst nach einem Klick ab („Ton für Alarme einschalten“).

![Alarme](docs/images/alarme.png)

**Optional Teams:** Ist ein Teams-Workflow freigegeben, gehen dieselben Meldungen zusätzlich als Karte in einen
Kanal. Im Kanal unter `…` → **Workflows** die Vorlage „Beim Empfang einer Webhookanfrage in einem Kanal posten“
wählen, die Adresse als `TEAMS_WEBHOOK_URL` eintragen und unter **Alarme** „Testnachricht senden“ klicken. Der
Workflow gehört dem Konto, das ihn anlegt; am besten ein Funktionskonto verwenden.

### Wandanzeige

Die Wandanzeige (`http://<server>/#/wall?key=<KIOSK_KEY>`, für einen Standort mit `&standort=<Nummer>`) zeigt
für alle oder einen Standort auf einen Blick:

![Wandanzeige für einen Standort](docs/images/wandanzeige-standort.png)

- **Kennzahlen:** Räume überwacht, Meeting läuft, Störungen jetzt, behoben heute und diese Woche, Verfügbarkeit
  der Woche mit durchschnittlicher Behebungszeit, Auslastung der Woche, Meetings der Woche
- **Alle Räume als Kacheln**, gruppiert nach Standort und Gebäude: grün frei, blau Meeting, gelb Warnung,
  rot offline, roter Rahmen = offener Alarm. Ab 49 Räumen werden die Kacheln kompakter.
- **Aktuelle Störungen**, die **fünf meistgenutzten Räume** der Woche und ein **Wochendiagramm** mit Meetings und
  Störungen je Tag

Berechnung:
- **Verfügbarkeit:** Anteil der Zeit seit Montag 0 Uhr, in der für die Räume kein Alarm bestand
- **Behebungszeit:** durchschnittliche Dauer vom Alarm bis zur Entwarnung
- **Auslastung:** Anteil der Arbeitszeit (`WORK_DAYS`, `WORK_START`–`WORK_END`), in der in den Räumen ein Meeting lief

## Betrieb

### Updates

In der VM im Projektordner:

```bash
git pull
docker compose up -d --build
```

Ändert sich der Ordner `agent/`, den Agent auf den PCs aktualisieren (siehe oben).

### Datensicherung und Wiederherstellung

`deploy/backup.sh` sichert die Datenbank und die `.env` nach `BACKUP_DIR`. Die Sicherung der `.env` enthält alle
Passwörter und Schlüssel; das Ziel darf nur für Admins lesbar sein.

Wiederherstellen (ersetzt den aktuellen Datenbestand):

```bash
./deploy/restore.sh /mnt/backup/crestron-<Datum>.dump
```

Den Ablauf einmal testen, z. B. auf einer zweiten VM.

### Protokolle

```bash
docker compose logs -f app       # Server
docker compose logs db           # Datenbank
cat backup.log                   # Datensicherung
```

## Fehlersuche

| Problem | Ursache und Lösung |
| --- | --- |
| „Ausführung von Skripts ist auf diesem System deaktiviert“ | Skripte immer mit `powershell -ExecutionPolicy Bypass -File …` starten. Kommt die Meldung trotzdem, sperrt eine Gruppenrichtlinie die Ausführung (`Get-ExecutionPolicy -List`). |
| `LastTaskResult` bleibt `267009` | Der Agent hängt, meist erreicht der PC den Server nicht. `Test-NetConnection <server> -Port 80` prüfen. |
| PC erreicht den Server nicht, Ping geht | Firewall zwischen den Netzen oder auf dem Server-PC. Port 80 lokal am Server-PC testen (`Test-NetConnection localhost -Port 80`), dann über seine Adresse, dann vom Teams-Rooms-PC. |
| VM bekommt bei Netzwerkbrücke keine Adresse | Der Switch-Port nutzt Network Access Control und kennt die MAC der VM nicht. VM auf NAT stellen (siehe Schritt 2). |
| „permission denied … docker.sock“ | Benutzer ist nicht in der Gruppe `docker`: `sudo usermod -aG docker $USER`, neu anmelden. |
| Touchpanel: „API-Abfrage fehlgeschlagen: Anmeldung fehlgeschlagen“ | Unter **Einstellungen → Crestron-Zugangsdaten** prüfen, welches Profil für den Raum gilt (Anzeige unter **Räume**). Anmeldung an der Weboberfläche des Panels mit denselben Daten testen. |
| Touchpanel/AirMedia: „API-Abfrage fehlgeschlagen: … HTTP 403“ | Die Meldung nennt den Schritt. **Anmeldung abgelehnt (403)**: Das Passwort stimmt nicht oder das Konto ist nach Fehlversuchen gesperrt. Mit denselben Daten im Browser am Panel anmelden. Nach einer abgelehnten Anmeldung versucht der Agent es mit denselben Zugangsdaten erst nach 30 Minuten wieder, damit er das Konto nicht dauerhaft sperrt; nach einer Änderung der Zugangsdaten sofort. **Geräteinfo: 403**: Konto ohne Administratorrechte oder das Gerät verlangt ein anderes Anmeldeverfahren. Zur Klärung am Teams-Rooms-PC einmalig `agent\test-crestron.ps1 -Ip <Adresse des Panels> -User admin` starten (Adresse steht auf der Geräteseite) und die Ausgabe auswerten; sie enthält keine Passwörter. |
| „Agent-Schlüssel gehört zu … nicht zu …“ (409) bzw. Warnung „Agent-Schlüssel wird auch von … benutzt“ | Ein PC wurde mit dem Schlüssel eines anderen PCs installiert (`-Token` statt `-EnrollKey` oder kopierte `agent-config.json`). Der Server lehnt seine Meldungen ab. Den betroffenen PC mit `-EnrollKey` neu installieren; er bekommt dann einen eigenen Eintrag. |
| Neuer PC erscheint nicht | Testlauf mit `-DryRun` am PC; `errors` ansehen. `AGENT_ENROLL_KEY` am Server gesetzt und identisch? |
| Teams-Rooms-App „läuft nicht“, während ein Admin angemeldet ist | Normal: Bei Admin-Anmeldung ist die App beendet. |
| Meeting wird nicht erkannt | `tools/meeting-debug.ps1 -Install` am PC starten, Meeting durchführen und `C:\ProgramData\CrestronOnPrem\meeting-debug.log` auswerten. Die letzte Meldung des Agents steht in `last-report.json`. |
| Wandanzeige leer oder Hinweis auf Schlüssel | `KIOSK_KEY` in der `.env` und in der Adresse der Wandanzeige vergleichen. |

## Bekannte Grenzen

- Die Verbindung läuft per HTTP und ist nicht verschlüsselt. Wer im Netz mitlesen kann, sieht Anmeldedaten des
  Webinterfaces, die Agent-Schlüssel und das Crestron-Admin-Konto, das der Server an die Agents gibt.
- Firmware-Updates und Konfiguration der Geräte sind nicht enthalten; dafür bleibt das Crestron-Toolbox bzw. die
  Weboberfläche der Geräte.
- Ob ein Samsung-Display eingeschaltet ist, lässt sich über HDMI nicht sicher erkennen.
- Tabellen werden beim Start angelegt. Für spätere Änderungen am Datenmodell kommen Migrationen dazu.

## Projektstruktur und Entwicklung

| Ordner | Inhalt |
| --- | --- |
| `backend/` | Server (Python, FastAPI): API, Überwachung, Alarme, Tests |
| `frontend/` | Webinterface und Wandanzeige (Vue, TypeScript) |
| `agent/` | Agent für die Teams-Rooms-PCs: `install-agent.ps1`, `mtr-agent.ps1` |
| `deploy/` | Datensicherung: `backup.sh`, `install-backup.sh`, `restore.sh` |
| `tools/` | `host-vm-autostart.ps1` (VM-Autostart), `meeting-debug.ps1` (Diagnose Meeting-Erkennung), `port-test.ps1` (Ports im Raum prüfen) |
| `docs/images/` | Bilder für dieses README |

Lokal entwickeln:

```bash
# Server
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
APP_SECRET=$(openssl rand -hex 32) ADMIN_PASSWORD=dev-passwort-123 uvicorn app.main:app --reload

# Webinterface (zweites Terminal, leitet /api an den Server weiter)
cd frontend
npm install
npm run dev
```

Ohne `DATABASE_URL` nutzt der Server eine lokale SQLite-Datei, im Betrieb PostgreSQL.
