"""Abfrage von Crestron-Geraeten ueber die lokale CresNext-API (HTTPS).

Ablauf laut Crestron-Doku: Anmeldung ueber /userlogin.html, danach werden die Sitzungs-
Cookies und das CREST-XSRF-TOKEN bei jeder Anfrage mitgeschickt. Objekte liegen unter /Device/...
Die genauen Feldnamen unterscheiden sich je Modell und Firmware; deshalb wird defensiv gelesen.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import httpx


class CresNextError(Exception):
    pass


@dataclass
class CresNextInfo:
    model: str = ""
    serial: str = ""
    mac: str = ""
    firmware: str = ""
    hostname: str = ""
    raw: dict = field(default_factory=dict)


def _first(d: dict, *keys: str) -> str:
    for k in keys:
        v = d.get(k)
        if v not in (None, ""):
            return str(v)
    return ""


def parse_device_info(payload: dict) -> CresNextInfo:
    info = (payload.get("Device") or {}).get("DeviceInfo") or {}
    return CresNextInfo(
        model=_first(info, "Model", "ModelName", "Name"),
        serial=_first(info, "SerialNumber", "Serial"),
        mac=_first(info, "MacAddress", "MACAddress"),
        firmware=_first(info, "DeviceVersion", "PufVersion", "FirmwareVersion", "Version"),
        raw=info,
    )


async def query(ip: str, username: str, password: str, verify_tls: bool = False,
                timeout: float = 8.0) -> CresNextInfo:
    base = f"https://{ip}"
    headers = {"Origin": base, "Referer": f"{base}/userlogin.html"}
    async with httpx.AsyncClient(base_url=base, verify=verify_tls, timeout=timeout, headers=headers) as client:
        # 1. Startseite des Logins holt das TRACKID-Cookie
        await client.get("/userlogin.html")
        # 2. Anmeldung
        r = await client.post("/userlogin.html", data={"login": username, "passwd": password})
        if r.status_code >= 400 or ("userstr" not in client.cookies and "AuthByPasswd" not in client.cookies):
            raise CresNextError(f"Anmeldung fehlgeschlagen (HTTP {r.status_code})")
        token = r.headers.get("CREST-XSRF-TOKEN")
        if token:
            client.headers["X-CREST-XSRF-TOKEN"] = token
        try:
            r = await client.get("/Device/DeviceInfo")
            if r.status_code != 200:
                raise CresNextError(f"DeviceInfo nicht lesbar (HTTP {r.status_code})")
            info = parse_device_info(r.json())
            r = await client.get("/Device/Ethernet/HostName")
            if r.status_code == 200:
                info.hostname = str(((r.json().get("Device") or {}).get("Ethernet") or {}).get("HostName") or "")
        finally:
            try:
                await client.get("/logout")
            except httpx.HTTPError:
                pass
    return info
