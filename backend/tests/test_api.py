def test_login_required(client):
    assert client.get("/api/devices").status_code == 401


def test_wrong_password(client):
    assert client.post("/api/login", json={"username": "admin", "password": "falsch"}).status_code == 401


def _room(c):
    site = c.post("/api/locations", json={"name": "Hamburg", "kind": "site"}).json()
    b = c.post("/api/locations", json={"name": "Haus A", "kind": "building", "parent_id": site["id"]}).json()
    f = c.post("/api/locations", json={"name": "3. OG", "kind": "floor", "parent_id": b["id"]}).json()
    return c.post("/api/locations", json={"name": "Raum 3.14", "kind": "room", "parent_id": f["id"]}).json()


def test_hierarchy_rules(logged_in):
    c = logged_in
    r = c.post("/api/locations", json={"name": "Etage ohne Haus", "kind": "floor"})
    assert r.status_code == 400
    room = _room(c)
    assert room["kind"] == "room"


def test_device_password_not_returned(logged_in):
    c = logged_in
    room = _room(c)
    r = c.post("/api/devices", json={"name": "Panel", "kind": "cresnext", "ip": "10.0.0.11",
                                     "room_id": room["id"], "username": "svc", "password": "geheim"})
    assert r.status_code == 201
    body = r.json()
    assert body["has_password"] is True
    assert "geheim" not in r.text


def test_device_only_in_room(logged_in):
    c = logged_in
    site = c.post("/api/locations", json={"name": "S", "kind": "site"}).json()
    r = c.post("/api/devices", json={"name": "X", "kind": "ping", "room_id": site["id"]})
    assert r.status_code == 400


def test_agent_report_and_overview(logged_in):
    c = logged_in
    room = _room(c)
    dev = c.post("/api/devices", json={"name": "MTR-PC", "kind": "mtr_pc", "room_id": room["id"]}).json()
    token = c.post(f"/api/devices/{dev['id']}/agent-token").json()["token"]

    assert c.post("/api/agent/report", json={}, headers={"X-Agent-Token": "falsch"}).status_code == 401

    report = {"hostname": "MTR-314", "manufacturer": "Crestron", "model": "CCC-110-T", "serial": "ABC123",
              "os_version": "Windows 11 IoT", "mtr_app_running": True, "in_meeting": True,
              "peripherals": [{"name": "UC-SB1-CAM", "status": "OK"}]}
    assert c.post("/api/agent/report", json=report, headers={"X-Agent-Token": token}).status_code == 200

    d = c.get(f"/api/devices/{dev['id']}").json()
    assert d["status"] == "online"
    assert d["serial"] == "ABC123"
    overview = c.get("/api/overview").json()
    assert overview[0]["in_meeting"] is True
    assert overview[0]["path"] == "Hamburg / Haus A / 3. OG"

    report["mtr_app_running"] = False
    c.post("/api/agent/report", json=report, headers={"X-Agent-Token": token})
    assert c.get(f"/api/devices/{dev['id']}").json()["status"] == "warning"

    events = c.get(f"/api/devices/{dev['id']}/events").json()
    assert {e["type"] for e in events} >= {"status", "usage"}

    report["mtr_app_running"] = True
    report["expected_displays"] = 2
    report["displays"] = [{"manufacturer": "SAM", "model": "QM55C", "serial": "H4ZT900123", "active": True}]
    c.post("/api/agent/report", json=report, headers={"X-Agent-Token": token})
    d = c.get(f"/api/devices/{dev['id']}").json()
    assert d["status"] == "warning" and "1 von 2 Displays" in d["status_reason"]
    report["displays"].append({"manufacturer": "SAM", "model": "QM55C", "serial": "H4ZT900124", "active": True})
    c.post("/api/agent/report", json=report, headers={"X-Agent-Token": token})
    assert c.get(f"/api/devices/{dev['id']}").json()["status"] == "online"

    inv = c.get("/api/inventory").json()
    assert any(r["serial"] == "H4ZT900124" for r in inv)
    assert any(r["model"] == "UC-SB1-CAM" for r in inv)
    assert c.get("/api/analytics?days=7").status_code == 200


def test_cannot_delete_last_user(logged_in):
    me = logged_in.get("/api/me").json()
    assert logged_in.delete(f"/api/users/{me['id']}").status_code == 400


def test_check_now_marks_unreachable_offline(logged_in):
    c = logged_in
    room = _room(c)
    # 192.0.2.0/24 ist ein Dokumentationsnetz und nie erreichbar
    dev = c.post("/api/devices", json={"name": "Display", "kind": "samsung_mdc", "ip": "192.0.2.1",
                                       "room_id": room["id"]}).json()
    d = c.post(f"/api/devices/{dev['id']}/check").json()
    assert d["status"] == "offline"


def test_agent_reports_crestron_devices_in_room(logged_in, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "crestron_username", "admin")
    monkeypatch.setattr(settings, "crestron_password", "geheim")

    c = logged_in
    room = _room(c)
    pc = c.post("/api/devices", json={"name": "MTR-PC", "kind": "mtr_pc", "room_id": room["id"]}).json()
    token = c.post(f"/api/devices/{pc['id']}/agent-token").json()["token"]
    h = {"X-Agent-Token": token}

    assert c.get("/api/agent/config").status_code == 401
    cfg = c.get("/api/agent/config", headers=h).json()
    assert cfg["crestron_username"] == "admin" and cfg["room_macs"] == []

    panel = {"ip": "10.7.154.20", "hostname": "TS-1080-RAUM314", "mac": "00-10-7F-AA-BB-CC",
             "model": "TS-1080-UC-B", "serial": "2214NEJ01234", "api_ok": True, "paired": True}
    airmedia = {"ip": "10.7.154.21", "hostname": "AM-3200-RAUM314", "mac": "00107faabbdd",
                "model": "AM-3200-WF"}
    report = {"hostname": "A-AS1000150", "ip": "10.7.154.8", "mac": "AA-BB-CC-DD-EE-FF",
              "mtr_app_running": True, "crestron_discovery_ran": True, "crestron_devices": [panel, airmedia]}
    assert c.post("/api/agent/report", json=report, headers=h).status_code == 200
    me = c.get(f"/api/devices/{pc['id']}").json()
    assert me["ip"] == "10.7.154.8" and me["mac"] == "aa:bb:cc:dd:ee:ff"

    devs = {d["hostname"]: d for d in c.get("/api/devices").json() if d["kind"] == "cresnext"}
    # Touchpanel ist mit dem PC verbunden -> gehoert zum Raum
    assert devs["TS-1080-RAUM314"]["room_id"] == room["id"]
    assert devs["TS-1080-RAUM314"]["status"] == "online"
    assert devs["TS-1080-RAUM314"]["mac"] == "00:10:7f:aa:bb:cc"
    # AirMedia hat keine Verbindung -> ohne Raum, muss einmal zugeordnet werden
    am = devs["AM-3200-RAUM314"]
    assert am["room_id"] is None and am["status"] == "unknown"
    assert c.get("/api/agent/config", headers=h).json()["room_macs"] == ["00:10:7f:aa:bb:cc"]

    upd = {k: am[k] for k in ("name", "kind", "ip", "model", "serial", "mac", "firmware", "hostname")}
    upd["room_id"] = room["id"]
    assert c.put(f"/api/devices/{am['id']}", json=upd).status_code == 200
    airmedia.update({"api_ok": False, "api_error": "Anmeldung fehlgeschlagen"})
    c.post("/api/agent/report", json=report, headers=h)
    assert c.get(f"/api/devices/{am['id']}").json()["status"] == "warning"

    # Neue IP per DHCP: dasselbe Geraet wird ueber die MAC wiedererkannt, kein Duplikat
    panel_id = devs["TS-1080-RAUM314"]["id"]
    panel["ip"] = "10.7.154.77"
    report["crestron_devices"] = [panel]
    c.post("/api/agent/report", json=report, headers=h)
    cres = [d for d in c.get("/api/devices").json() if d["kind"] == "cresnext"]
    assert len(cres) == 2
    assert next(d for d in cres if d["id"] == panel_id)["ip"] == "10.7.154.77"
    # AirMedia nicht mehr gefunden -> offline
    assert c.get(f"/api/devices/{am['id']}").json()["status"] == "offline"

    # Agent eines Nachbarraums im selben Subnetz aendert am Touchpanel nur die IP
    other = c.post("/api/locations", json={"name": "Raum 3.15", "kind": "room",
                                           "parent_id": room["parent_id"]}).json()
    pc2 = c.post("/api/devices", json={"name": "MTR-PC-2", "kind": "mtr_pc", "room_id": other["id"]}).json()
    t2 = c.post(f"/api/devices/{pc2['id']}/agent-token").json()["token"]
    seen_from_neighbor = dict(panel, ip="10.7.154.78", api_ok=None, paired=False)
    c.post("/api/agent/report", json={"crestron_discovery_ran": True, "crestron_devices": [seen_from_neighbor]},
           headers={"X-Agent-Token": t2})
    p = c.get(f"/api/devices/{panel_id}").json()
    assert p["room_id"] == room["id"] and p["status"] == "online" and p["ip"] == "10.7.154.78"

    # Aeltere Agents ohne Suche aendern nichts
    c.post("/api/agent/report", json={"hostname": "A-AS1000150", "mtr_app_running": True}, headers=h)
    assert len([d for d in c.get("/api/devices").json() if d["kind"] == "cresnext"]) == 2


def test_found_devices_suggested_on_room_page(logged_in):
    c = logged_in
    room = _room(c)
    other = c.post("/api/locations", json={"name": "Raum 3.15", "kind": "room", "parent_id": room["parent_id"]}).json()
    tokens = []
    for name, r in (("PC-1", room), ("PC-2", other)):
        pc = c.post("/api/devices", json={"name": name, "kind": "mtr_pc", "room_id": r["id"]}).json()
        tokens.append({"X-Agent-Token": c.post(f"/api/devices/{pc['id']}/agent-token").json()["token"]})
    am1 = {"ip": "10.7.154.21", "hostname": "AM-RAUM314", "mac": "00107f000001", "model": "AM-3200-WF"}
    am2 = {"ip": "10.7.154.22", "hostname": "AM-RAUM315", "mac": "00107f000002", "model": "AM-3200-WF"}
    c.post("/api/agent/report", json={"crestron_discovery_ran": True, "crestron_devices": [am1, am2]}, headers=tokens[0])
    c.post("/api/agent/report", json={"crestron_discovery_ran": True, "crestron_devices": [am2]}, headers=tokens[1])

    found = c.get(f"/api/devices/found-near/{room['id']}").json()
    assert [f["device"]["hostname"] for f in found] == ["AM-RAUM314", "AM-RAUM315"]
    assert found[0]["other_rooms"] == [] and found[1]["other_rooms"][0].endswith("/ Raum 3.15")
    assert c.get(f"/api/devices/found-near/{room['parent_id']}").json() == []

    assert c.post(f"/api/devices/{found[0]['device']['id']}/assign", json={"room_id": room["parent_id"]}).status_code == 400
    d = c.post(f"/api/devices/{found[0]['device']['id']}/assign", json={"room_id": room["id"]}).json()
    assert d["room_id"] == room["id"]
    assert [f["device"]["hostname"] for f in c.get(f"/api/devices/found-near/{room['id']}").json()] == ["AM-RAUM315"]
    ov = next(r for r in c.get("/api/overview").json() if r["id"] == room["id"])
    assert ov["cells"]["airmedia"]["state"] != "none"


def test_collector_leaves_agent_managed_devices_alone():
    import asyncio
    from datetime import timedelta

    from app.collector.runner import Target, probe
    from app.models import DeviceKind, DeviceStatus, utcnow

    fresh = Target(1, DeviceKind.cresnext, "10.7.154.20", "", "", 0, None, utcnow().isoformat())
    assert asyncio.run(probe(fresh)).status is None
    old = Target(1, DeviceKind.cresnext, "10.7.154.20", "", "", 0, None,
                 (utcnow() - timedelta(hours=1)).isoformat())
    r = asyncio.run(probe(old))
    assert r.status == DeviceStatus.unknown


def test_discovery_without_mac_creates_no_duplicates_and_skips_pcs(logged_in):
    c = logged_in
    room = _room(c)
    pc = c.post("/api/devices", json={"name": "MTR-PC", "kind": "mtr_pc", "room_id": room["id"]}).json()
    token = c.post(f"/api/devices/{pc['id']}/agent-token").json()["token"]
    h = {"X-Agent-Token": token}
    other_pc = {"ip": "10.7.154.9", "hostname": "A-AS1000102", "model": "CCC-110-T", "discovery": "CCC-110-T [v1.0]"}
    known_pc = {"ip": "10.7.154.8", "hostname": "MTR-ANDERER"}
    c.post("/api/devices", json={"name": "Anderer PC", "kind": "mtr_pc", "hostname": "mtr-anderer"})
    am = {"ip": "10.7.154.30", "hostname": "AM-3200-FLUR", "model": "AM-3200-WF"}
    for _ in range(3):
        c.post("/api/agent/report", json={"crestron_discovery_ran": True,
                                          "crestron_devices": [other_pc, known_pc, am]}, headers=h)
    cres = [d for d in c.get("/api/devices").json() if d["kind"] == "cresnext"]
    assert [d["hostname"] for d in cres] == ["AM-3200-FLUR"]


def test_agent_reports_missing_camera_microphone_speaker(logged_in):
    c = logged_in
    pc = c.post("/api/devices", json={"name": "MTR-PC", "kind": "mtr_pc"}).json()
    token = c.post(f"/api/devices/{pc['id']}/agent-token").json()["token"]
    h = {"X-Agent-Token": token}
    body = {"mtr_app_running": True, "expect_audio_video": True,
            "cameras": [], "microphones": [], "speakers": ["Lautsprecher (UC-SB1-CAM)"]}
    c.post("/api/agent/report", json=body, headers=h)
    d = c.get(f"/api/devices/{pc['id']}").json()
    assert d["status"] == "warning"
    assert "Kamera nicht verfügbar" in d["status_reason"] and "Mikrofon nicht verfügbar" in d["status_reason"]
    assert "Lautsprecher" not in d["status_reason"]
    # aelterer Agent ohne die Felder: keine Warnung
    c.post("/api/agent/report", json={"mtr_app_running": True}, headers=h)
    assert c.get(f"/api/devices/{pc['id']}").json()["status"] == "online"


def test_overview_shows_pc_uptime_and_disk(logged_in):
    c = logged_in
    room = _room(c)
    pc = c.post("/api/devices", json={"name": "MTR-PC", "kind": "mtr_pc", "room_id": room["id"]}).json()
    token = c.post(f"/api/devices/{pc['id']}/agent-token").json()["token"]
    c.post("/api/agent/report", json={"uptime_seconds": 8010, "disk_free_gb": 157.7},
           headers={"X-Agent-Token": token})
    r = next(x for x in c.get("/api/overview").json() if x["id"] == room["id"])
    assert r["pc_uptime_seconds"] == 8010 and r["pc_disk_free_gb"] == 157.7


def test_meeting_from_teams_call_state_and_mtr_hardware(logged_in):
    c = logged_in
    room = _room(c)
    pc = c.post("/api/devices", json={"name": "MTR-PC", "kind": "mtr_pc", "room_id": room["id"]}).json()
    token = c.post(f"/api/devices/{pc['id']}/agent-token").json()["token"]
    h = {"X-Agent-Token": token}
    hw = {"Conference Microphone": "Healthy", "Conference Speaker": "Unhealthy", "Camera": "Healthy",
          "Motion Sensor": "Unhealthy", "UniversalTouchConsole": "NotApplicable"}
    # kurzes Meeting komplett zwischen zwei Meldungen
    c.post("/api/agent/report", headers=h, json={
        "mtr_app_running": True, "expect_audio_video": True, "cameras": [], "microphones": [], "speakers": [],
        "mtr_hardware": hw, "in_meeting": False, "call_state": "Idle",
        "call_events": [{"ts": "2026-12-16T15:11:36+01:00", "state": "InACall"},
                        {"ts": "2026-12-16T15:14:31+01:00", "state": "PostCall"},
                        {"ts": "2026-12-16T15:14:33+01:00", "state": "Idle"}]})
    d = c.get(f"/api/devices/{pc['id']}").json()
    assert d["status_reason"] == "Lautsprecher nicht verfügbar"   # Bewegungsmelder zaehlt nicht
    evs = [e for e in c.get(f"/api/devices/{pc['id']}/events").json() if e["type"] == "usage"]
    assert sorted(e["value"] for e in evs) == ["off", "on"]
    # laufendes Meeting
    c.post("/api/agent/report", headers=h, json={"in_meeting": True, "call_state": "InACall",
           "call_events": [{"ts": "2026-12-16T15:20:00+01:00", "state": "InACall"}]})
    r = next(x for x in c.get("/api/overview").json() if x["id"] == room["id"])
    assert r["in_meeting"] is True


def test_agent_enroll_with_shared_key(logged_in, monkeypatch):
    from app.config import settings
    c = logged_in
    monkeypatch.setattr(settings, "agent_enroll_key", "")
    assert c.post("/api/agent/enroll", json={"hostname": "A-AS1000150"}, headers={"X-Enroll-Key": "x"}).status_code == 401
    monkeypatch.setattr(settings, "agent_enroll_key", "gemeinsam")
    assert c.post("/api/agent/enroll", json={"hostname": "A-AS1000150"}, headers={"X-Enroll-Key": "falsch"}).status_code == 401
    r = c.post("/api/agent/enroll", json={"hostname": "A-AS1000150", "serial": "2624OMA20173", "mac": "AA-BB-CC-DD-EE-01"},
               headers={"X-Enroll-Key": "gemeinsam"}).json()
    t1, dev_id = r["token"], r["device_id"]
    assert c.post("/api/agent/report", json={"mtr_app_running": True}, headers={"X-Agent-Token": t1}).status_code == 200
    d = c.get(f"/api/devices/{dev_id}").json()
    assert d["kind"] == "mtr_pc" and d["room_id"] is None and d["serial"] == "2624OMA20173"
    # erneute Anmeldung (z. B. Neuinstallation): gleicher PC, neuer Schluessel, alter ungueltig
    r2 = c.post("/api/agent/enroll", json={"hostname": "a-as1000150"}, headers={"X-Enroll-Key": "gemeinsam"}).json()
    assert r2["device_id"] == dev_id and r2["token"] != t1
    assert c.post("/api/agent/report", json={}, headers={"X-Agent-Token": t1}).status_code == 401
    assert len([x for x in c.get("/api/devices").json() if x["kind"] == "mtr_pc"]) == 1


def test_alerts_list_teams_ack_and_kiosk(logged_in, monkeypatch):
    from datetime import timedelta

    from app.alerts import evaluate
    from app.config import settings
    from app.db import SessionLocal
    from app.models import utcnow

    monkeypatch.setattr(settings, "teams_webhook_url", "https://example.invalid/hook")
    monkeypatch.setattr(settings, "alert_delay", 300)
    monkeypatch.setattr(settings, "kiosk_key", "wand")
    c = logged_in
    room = _room(c)
    pc = c.post("/api/devices", json={"name": "MTR-PC", "kind": "mtr_pc", "room_id": room["id"]}).json()
    token = c.post(f"/api/devices/{pc['id']}/agent-token").json()["token"]
    h = {"X-Agent-Token": token}
    sent = []
    ok = {"v": True}

    def report(**kw):
        c.post("/api/agent/report", headers=h, json={"mtr_app_running": True, **kw})

    def run(minutes):
        with SessionLocal() as db:
            return evaluate(db, now=utcnow() + timedelta(minutes=minutes),
                            sender=lambda p: (sent.append(p), ok["v"])[1])

    report(mtr_app_running=False, disk_free_gb=3.0)
    assert run(0) == 0 and c.get("/api/alerts").json()["open"] == []   # noch innerhalb der Verzoegerung
    ok["v"] = False                                    # Teams nicht erreichbar
    assert run(6) == 1
    a = c.get("/api/alerts").json()
    assert len(a["open"]) == 1 and "Teams-Rooms-App" in a["open"][0]["problems"][0]
    assert not any("Speicher" in p for p in a["open"][0]["problems"])
    ok["v"] = True
    assert run(7) == 0 and len(sent) == 2               # Teams-Versand wiederholt, kein neues Ereignis
    assert run(8) == 0 and len(sent) == 2

    # Quittieren nur angemeldet; Wandanzeige darf lesen, aber nicht quittieren
    c.cookies.clear()
    assert c.get("/api/alerts").status_code == 401
    assert c.get("/api/alerts", headers={"X-Kiosk-Key": "falsch"}).status_code == 401
    assert c.get("/api/alerts", headers={"X-Kiosk-Key": "wand"}).status_code == 200
    assert c.get("/api/overview", headers={"X-Kiosk-Key": "wand"}).status_code == 200
    assert c.post(f"/api/alerts/{room['id']}/ack", headers={"X-Kiosk-Key": "wand"}).status_code == 401
    assert c.get("/api/devices", headers={"X-Kiosk-Key": "wand"}).status_code == 401
    c.post("/api/login", json={"username": "admin", "password": "admin-passwort-123"})
    assert c.post(f"/api/alerts/{room['id']}/ack").status_code == 200
    assert c.get("/api/alerts").json()["open"][0]["ack_by"] == "admin"

    # neues Problem: wieder unquittiert, Aktualisierung in Teams
    report(mtr_app_running=False, expect_audio_video=True, mtr_hardware={"Camera": "Unhealthy"})
    assert run(9) == 1 and "Geändert" in str(sent[-1])
    assert c.get("/api/alerts").json()["open"][0]["ack_at"] is None
    report()
    assert run(10) == 1 and "Behoben" in str(sent[-1])
    hist = c.get("/api/alerts").json()
    assert hist["open"] == [] and [e["kind"] for e in hist["history"]][:4] == ["resolved", "changed", "ack", "raised"]

    # kurzer Aussetzer unter der Verzoegerung: kein Alarm
    report(mtr_app_running=False)
    assert run(11) == 0
    report()
    assert run(12) == 0 and c.get("/api/alerts").json()["open"] == []


def test_wallboard_kpis(logged_in, monkeypatch):
    from datetime import timedelta

    from app.alerts import evaluate
    from app.config import settings
    from app.db import SessionLocal
    from app.models import utcnow

    monkeypatch.setattr(settings, "alert_delay", 0)
    monkeypatch.setattr(settings, "kiosk_key", "wand")
    c = logged_in
    room = _room(c)
    pc = c.post("/api/devices", json={"name": "MTR-PC", "kind": "mtr_pc", "room_id": room["id"]}).json()
    token = c.post(f"/api/devices/{pc['id']}/agent-token").json()["token"]
    h = {"X-Agent-Token": token}
    now = utcnow()
    c.post("/api/agent/report", headers=h, json={"mtr_app_running": False, "in_meeting": True, "call_events": [
        {"ts": (now - timedelta(minutes=30)).isoformat(), "state": "InACall"}]})
    with SessionLocal() as db:
        evaluate(db)
    w = c.get("/api/wallboard", headers={"X-Kiosk-Key": "wand"}).json()
    assert w["rooms_total"] >= 1 and w["rooms_in_meeting"] == 1 and w["rooms_with_alarm"] == 1
    assert w["meetings_week"] == 1 and 0.4 < w["meeting_hours_week"] < 0.6
    assert len(w["days"]) == 7 and sum(d["alarms"] for d in w["days"]) == 1
    c.post("/api/agent/report", headers=h, json={"mtr_app_running": True})
    with SessionLocal() as db:
        evaluate(db)
    w = c.get("/api/wallboard", headers={"X-Kiosk-Key": "wand"}).json()
    assert w["rooms_with_alarm"] == 0 and w["resolved_today"] == 1 and w["resolved_week"] == 1
    assert w["availability_week"] is not None and w["availability_week"] <= 100


def test_wallboard_top_rooms_and_utilization(logged_in, monkeypatch):
    from datetime import datetime, time, timedelta
    from zoneinfo import ZoneInfo

    from app.config import settings
    from app.models import utcnow

    monkeypatch.setattr(settings, "work_days", [1, 2, 3, 4, 5, 6, 7])   # unabhaengig vom Wochentag des Testlaufs
    monkeypatch.setattr(settings, "work_start", 0)
    monkeypatch.setattr(settings, "work_end", 23)
    c = logged_in
    room = _room(c)
    other = c.post("/api/locations", json={"name": "Raum 3.15", "kind": "room", "parent_id": room["parent_id"]}).json()
    tz = ZoneInfo(settings.timezone)
    today0 = datetime.combine(utcnow().astimezone(tz).date(), time.min, tz)
    now = utcnow()
    for rm, minutes in ((room, 60), (other, 20)):
        pc = c.post("/api/devices", json={"name": f"PC {rm['name']}", "kind": "mtr_pc", "room_id": rm["id"]}).json()
        token = c.post(f"/api/devices/{pc['id']}/agent-token").json()["token"]
        start = max(today0, now - timedelta(minutes=minutes + 5))
        c.post("/api/agent/report", headers={"X-Agent-Token": token}, json={"call_events": [
            {"ts": start.isoformat(), "state": "InACall"},
            {"ts": (start + timedelta(minutes=minutes)).isoformat(), "state": "Idle"}]})
    w = c.get("/api/wallboard").json()
    names = [r["name"] for r in w["top_rooms"]]
    if now - today0 > timedelta(minutes=70):     # genug Zeit seit Mitternacht fuer beide Meetings
        assert names[:2] == [room["name"], "Raum 3.15"] and w["top_rooms"][0]["meeting_hours"] == 1.0
    assert w["utilization_week"] is not None and 0 < w["utilization_week"] <= 100


def test_wallboard_work_end_24(logged_in, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "work_start", 0)
    monkeypatch.setattr(settings, "work_end", 24)
    assert logged_in.get("/api/wallboard").status_code == 200


def test_room_resource_fields_and_agent_autofill(logged_in):
    c = logged_in
    room = _room(c)
    assert room["resource_name"] == "" and room["resource_email"] == ""
    pc = c.post("/api/devices", json={"name": "MTR-PC", "kind": "mtr_pc", "room_id": room["id"]}).json()
    token = c.post(f"/api/devices/{pc['id']}/agent-token").json()["token"]
    h = {"X-Agent-Token": token}
    c.post("/api/agent/report", headers=h, json={"mtr_account": "MR-Test@firma.de", "mtr_display_name": "MR Test"})
    r = next(x for x in c.get("/api/locations").json() if x["id"] == room["id"])
    assert r["resource_email"] == "MR-Test@firma.de" and r["resource_name"] == "MR Test"
    # anderes Konto am PC angemeldet: vom Agent eingetragene Werte folgen
    c.post("/api/agent/report", headers=h, json={"mtr_account": "MR-Neu@firma.de", "mtr_display_name": "MR Neu"})
    r = next(x for x in c.get("/api/locations").json() if x["id"] == room["id"])
    assert r["resource_email"] == "MR-Neu@firma.de" and r["resource_name"] == "MR Neu"
    # von Hand gepflegte Werte ueberschreibt der Agent nicht
    upd = {k: r[k] for k in ("name", "kind", "parent_id", "notes")} | {"resource_name": "Besprechung 1.12",
                                                                         "resource_email": "mr-1.12@firma.de"}
    assert c.put(f"/api/locations/{room['id']}", json=upd).status_code == 200
    c.post("/api/agent/report", headers=h, json={"mtr_account": "MR-Test@firma.de", "mtr_display_name": "MR Test"})
    c.post("/api/agent/report", headers=h, json={"mtr_account": "MR-Test@firma.de", "mtr_display_name": "MR Test"})
    o = next(x for x in c.get("/api/overview").json() if x["id"] == room["id"])
    assert o["resource_name"] == "Besprechung 1.12" and o["resource_email"] == "mr-1.12@firma.de"


def test_migration_adds_missing_columns(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    from app.migrate import add_missing_columns
    eng = create_engine(f"sqlite:///{tmp_path / 'alt.db'}")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE locations (id INTEGER PRIMARY KEY, name VARCHAR(128), kind VARCHAR(8), "
                          "parent_id INTEGER, notes TEXT)"))
        conn.execute(text("INSERT INTO locations (name, kind, notes) VALUES ('Raum', 'room', '')"))
    assert sorted(add_missing_columns(eng)) == ["locations.credential_profile_id", "locations.resource_email",
                                                 "locations.resource_name"]
    assert {"resource_name", "resource_email"} <= {c["name"] for c in inspect(eng).get_columns("locations")}
    assert add_missing_columns(eng) == []
    with eng.connect() as conn:
        assert conn.execute(text("SELECT resource_name FROM locations")).scalar() == ""


def test_token_of_other_pc_is_rejected_and_reenroll(logged_in, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "agent_enroll_key", "gemeinsam")
    c = logged_in
    e = {"X-Enroll-Key": "gemeinsam"}
    ccc = c.post("/api/agent/enroll", json={"hostname": "A-AS1000150", "serial": "2624OMA20173"}, headers=e).json()
    h = {"X-Agent-Token": ccc["token"]}
    assert c.post("/api/agent/report", headers=h, json={"hostname": "A-AS1000150", "mtr_app_running": True}).status_code == 200
    # zweiter PC mit kopiertem Schluessel: abgelehnt, Eintrag des CCC bleibt unveraendert
    r = c.post("/api/agent/report", headers=h, json={"hostname": "A-UC-ENGINE-7", "mtr_app_running": True})
    assert r.status_code == 409
    d = c.get(f"/api/devices/{ccc['device_id']}").json()
    assert d["hostname"] == "A-AS1000150"
    # der CCC meldet weiter, mit Hinweis auf den Konflikt
    c.post("/api/agent/report", headers=h, json={"hostname": "A-AS1000150", "mtr_app_running": True})
    d = c.get(f"/api/devices/{ccc['device_id']}").json()
    assert d["status"] == "warning" and "A-UC-ENGINE-7" in d["status_reason"]
    # der zweite PC meldet sich neu an und bekommt einen eigenen Eintrag
    uc = c.post("/api/agent/enroll", json={"hostname": "A-UC-ENGINE-7", "serial": "UC123"}, headers=e).json()
    assert uc["device_id"] != ccc["device_id"]
    # Kurzname und FQDN gelten als derselbe PC
    assert c.post("/api/agent/report", headers=h, json={"hostname": "a-as1000150.firma.local"}).status_code == 200
    # umbenannter PC wird an der Seriennummer wiedererkannt
    again = c.post("/api/agent/enroll", json={"hostname": "A-AS1000150-NEU", "serial": "2624OMA20173"}, headers=e).json()
    assert again["device_id"] == ccc["device_id"]


def test_settings_override_env_and_reset(logged_in):
    from app.config import settings
    c = logged_in
    s = c.get("/api/settings").json()
    assert s["alert_delay"]["source"] == "env"
    r = c.put("/api/settings", json={"alert_delay": 120, "work_days": [1, 2, 3], "public_url": "http://srv/"})
    assert r.status_code == 200 and settings.alert_delay == 120 and settings.work_days == [1, 2, 3]
    assert r.json()["public_url"]["value"] == "http://srv" and r.json()["alert_delay"]["source"] == "web"
    bad = c.put("/api/settings", json={"work_start": 18, "work_end": 9, "timezone": "Mond/Krater"})
    assert bad.status_code == 422 and {"work_end", "timezone"} <= set(bad.json()["detail"])
    key = c.post("/api/settings/generate/kiosk_key").json()["kiosk_key"]["value"]
    assert len(key) == 32 and settings.kiosk_key == key
    c.put("/api/settings", json={"alert_delay": None, "kiosk_key": None, "work_days": None, "public_url": None})
    assert c.get("/api/settings").json()["alert_delay"]["source"] == "env"


def test_credential_profiles_inheritance_and_agent_config(logged_in, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "agent_enroll_key", "")
    c = logged_in
    std = c.post("/api/credential-profiles", json={"name": "Standard", "username": "admin", "password": "std",
                                                   "is_default": True}).json()
    werk = c.post("/api/credential-profiles", json={"name": "Werk 2", "username": "werk", "password": "w2"}).json()
    assert c.post("/api/credential-profiles", json={"name": "werk 2"}).status_code == 400
    site = c.post("/api/locations", json={"name": "Süd", "kind": "site"}).json()
    bld = c.post("/api/locations", json={"name": "Werk 2", "kind": "building", "parent_id": site["id"],
                                         "credential_profile_id": werk["id"]}).json()
    room = c.post("/api/locations", json={"name": "Raum 1", "kind": "room", "parent_id": bld["id"]}).json()
    other = c.post("/api/locations", json={"name": "Raum 2", "kind": "room", "parent_id": site["id"]}).json()
    info = c.get(f"/api/locations/{room['id']}/credentials").json()
    assert info["profile"]["name"] == "Werk 2" and info["source_name"] == "Werk 2"
    assert c.get(f"/api/locations/{other['id']}/credentials").json()["profile"]["name"] == "Standard"

    pc = c.post("/api/devices", json={"name": "PC", "kind": "mtr_pc", "room_id": room["id"]}).json()
    c.post("/api/devices", json={"name": "Panel", "kind": "cresnext", "room_id": room["id"], "mac": "00107faabbcc",
                                 "username": "panel", "password": "geheim"})
    token = c.post(f"/api/devices/{pc['id']}/agent-token").json()["token"]
    cfg = c.get("/api/agent/config", headers={"X-Agent-Token": token}).json()
    assert cfg["crestron_username"] == "werk" and cfg["crestron_password"] == "w2"
    assert cfg["device_credentials"] == [{"mac": "00:10:7f:aa:bb:cc", "username": "panel", "password": "geheim"}]
    profiles = {p["name"]: p for p in c.get("/api/credential-profiles").json()}
    assert profiles["Werk 2"]["used_by"] == 1 and "password" not in profiles["Werk 2"]
    # Profil loeschen: Gebaeude erbt wieder das Standardprofil
    c.delete(f"/api/credential-profiles/{werk['id']}")
    assert c.get("/api/agent/config", headers={"X-Agent-Token": token}).json()["crestron_username"] == "admin"
    assert std["is_default"]


def test_location_filter_everywhere(logged_in, monkeypatch):
    from datetime import timedelta

    from app.alerts import evaluate
    from app.config import settings
    from app.db import SessionLocal
    from app.models import utcnow

    monkeypatch.setattr(settings, "alert_delay", 0)
    monkeypatch.setattr(settings, "teams_webhook_url", "")
    monkeypatch.setattr(settings, "kiosk_key", "wand")
    c = logged_in
    r1 = _room(c)                                    # Hamburg / Haus A / 3. OG / Raum 3.14
    site2 = c.post("/api/locations", json={"name": "Nürnberg", "kind": "site"}).json()
    b2 = c.post("/api/locations", json={"name": "Werk 1", "kind": "building", "parent_id": site2["id"]}).json()
    r2 = c.post("/api/locations", json={"name": "Raum 0.01", "kind": "room", "parent_id": b2["id"]}).json()
    c.post("/api/locations", json={"name": "Leer", "kind": "site"})
    for r in (r1, r2):
        pc = c.post("/api/devices", json={"name": f"PC-{r['id']}", "kind": "mtr_pc", "room_id": r["id"]}).json()
        t = c.post(f"/api/devices/{pc['id']}/agent-token").json()["token"]
        c.post("/api/agent/report", headers={"X-Agent-Token": t}, json={"mtr_app_running": r is r2})
    with SessionLocal() as db:
        evaluate(db, now=utcnow() + timedelta(minutes=1), sender=lambda p: True)

    h = {"X-Kiosk-Key": "wand"}
    c.cookies.clear()
    scopes = c.get("/api/scopes", headers=h).json()
    assert [s["label"] for s in scopes] == ["Hamburg", "Hamburg / Haus A", "Hamburg / Haus A / 3. OG",
                                            "Nürnberg", "Nürnberg / Werk 1"]
    hh = scopes[0]["id"]
    assert [r["id"] for r in c.get(f"/api/overview?location={hh}", headers=h).json()] == [r1["id"]]
    assert [r["id"] for r in c.get(f"/api/overview?location={site2['id']}", headers=h).json()] == [r2["id"]]
    assert len(c.get("/api/overview", headers=h).json()) == 2
    al = c.get(f"/api/alerts?location={hh}", headers=h).json()
    assert [a["room_id"] for a in al["open"]] == [r1["id"]] and all(e["room_id"] == r1["id"] for e in al["history"])
    assert c.get(f"/api/alerts?location={site2['id']}", headers=h).json() == {"open": [], "history": [], "teams": False}
    w = c.get(f"/api/wallboard?location={site2['id']}", headers=h).json()
    assert w["rooms_total"] == 1 and w["rooms_with_alarm"] == 0 and w["scope"]["name"] == "Nürnberg"
    assert c.get(f"/api/wallboard?location={hh}", headers=h).json()["rooms_with_alarm"] == 1
    assert c.get("/api/wallboard", headers=h).json()["scope"] is None
    c.post("/api/login", json={"username": "admin", "password": "admin-passwort-123"})
    assert [r["room_id"] for r in c.get(f"/api/analytics?location={b2['id']}").json()["rooms"]] == [r2["id"]]
