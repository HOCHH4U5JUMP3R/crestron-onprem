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
