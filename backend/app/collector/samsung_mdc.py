"""Samsung MDC (Multiple Display Control) ueber TCP-Port 1515.

Paketaufbau: 0xAA, Befehl, Display-ID, Datenlaenge, Daten..., Pruefsumme
Pruefsumme = Summe aller Bytes ausser dem Kopf 0xAA, modulo 256.
Antwort:     0xAA, 0xFF, Display-ID, Laenge, 'A' (ok) oder 'N' (Fehler), Befehl, Werte..., Pruefsumme

Hinweis: Neuere Firmware kann "Secured Protocol" (TLS + PIN) verlangen. Das ist hier
noch nicht umgesetzt und wird im Testraum geprueft.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

PORT = 1515
CMD_STATUS_DISPLAY = 0x0D
CMD_SERIAL = 0x0B
CMD_SW_VERSION = 0x0E
CMD_POWER = 0x11
CMD_MODEL_NAME = 0x8A


class MdcError(Exception):
    pass


def build_packet(cmd: int, display_id: int, data: bytes = b"") -> bytes:
    body = bytes([cmd & 0xFF, display_id & 0xFF, len(data)]) + data
    return bytes([0xAA]) + body + bytes([sum(body) & 0xFF])


def parse_response(packet: bytes, expected_cmd: int) -> bytes:
    if len(packet) < 7 or packet[0] != 0xAA or packet[1] != 0xFF:
        raise MdcError("Ungueltige Antwort")
    length = packet[3]
    if len(packet) < 5 + length:
        raise MdcError("Antwort unvollstaendig")
    body = packet[1:4 + length]
    if (sum(body) & 0xFF) != packet[4 + length]:
        raise MdcError("Pruefsumme falsch")
    ack, rcmd, values = packet[4], packet[5], packet[6:4 + length]
    if rcmd != expected_cmd:
        raise MdcError(f"Antwort auf falschen Befehl 0x{rcmd:02X}")
    if ack != ord("A"):
        raise MdcError(f"Display hat Befehl 0x{expected_cmd:02X} abgelehnt")
    return bytes(values)


async def _read_packet(reader: asyncio.StreamReader) -> bytes:
    head = await reader.readexactly(4)
    while head[0] != 0xAA:
        head = head[1:] + await reader.readexactly(1)
    rest = await reader.readexactly(head[3] + 1)
    return head + rest


@dataclass
class MdcInfo:
    power_on: bool | None = None
    serial: str = ""
    firmware: str = ""
    model: str = ""
    temperature_c: int | None = None


async def query(ip: str, display_id: int = 0, timeout: float = 4.0) -> MdcInfo:
    reader, writer = await asyncio.wait_for(asyncio.open_connection(ip, PORT), timeout)
    info = MdcInfo()

    async def ask(cmd: int) -> bytes:
        writer.write(build_packet(cmd, display_id))
        await writer.drain()
        return parse_response(await asyncio.wait_for(_read_packet(reader), timeout), cmd)

    try:
        info.power_on = (await ask(CMD_POWER))[:1] == b"\x01"
        for cmd, attr in ((CMD_SERIAL, "serial"), (CMD_SW_VERSION, "firmware"), (CMD_MODEL_NAME, "model")):
            try:
                setattr(info, attr, (await ask(cmd)).rstrip(b"\x00").decode("ascii", "replace").strip())
            except MdcError:
                pass
        try:
            status = await ask(CMD_STATUS_DISPLAY)
            if len(status) >= 5:
                info.temperature_c = status[4]
        except MdcError:
            pass
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass
    return info
