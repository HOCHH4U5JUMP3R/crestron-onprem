import pytest

from app.collector import cresnext, samsung_mdc


def test_mdc_packet_checksum():
    # Beispiel aus der MDC-Doku: Power-Status fuer Display-ID 0 -> AA 11 00 00 11
    assert samsung_mdc.build_packet(0x11, 0) == bytes([0xAA, 0x11, 0x00, 0x00, 0x11])


def test_mdc_parse_ack():
    body = bytes([0xFF, 0x00, 0x03, ord("A"), 0x11, 0x01])
    packet = bytes([0xAA]) + body + bytes([sum(body) & 0xFF])
    assert samsung_mdc.parse_response(packet, 0x11) == b"\x01"


def test_mdc_parse_nak_and_checksum():
    body = bytes([0xFF, 0x00, 0x03, ord("N"), 0x11, 0x01])
    packet = bytes([0xAA]) + body + bytes([sum(body) & 0xFF])
    with pytest.raises(samsung_mdc.MdcError):
        samsung_mdc.parse_response(packet, 0x11)
    with pytest.raises(samsung_mdc.MdcError):
        samsung_mdc.parse_response(packet[:-1] + b"\x00", 0x11)


def test_cresnext_device_info_parsing():
    payload = {"Device": {"DeviceInfo": {"Model": "TS-1070", "SerialNumber": "2112ABC", "MacAddress": "00.10.7f.aa",
                                         "PufVersion": "3.002.0034"}}}
    info = cresnext.parse_device_info(payload)
    assert (info.model, info.serial, info.firmware) == ("TS-1070", "2112ABC", "3.002.0034")


def _reply(cmd: int, values: bytes, ok: bool = True) -> bytes:
    body = bytes([0xFF, 0x01, 2 + len(values), ord("A") if ok else ord("N"), cmd]) + values
    return bytes([0xAA]) + body + bytes([sum(body) & 0xFF])


def test_mdc_query_against_fake_display(monkeypatch):
    import asyncio

    answers = {0x11: b"\x01", 0x0B: b"SN-QM55\x00", 0x0E: b"T-KTM2ELAKUC-1000.0", 0x8A: b"QM55C",
               0x0D: bytes([0, 0, 0, 0, 38, 0])}

    async def handler(reader, writer):
        try:
            while True:
                head = await reader.readexactly(4)
                await reader.readexactly(head[3] + 1)
                writer.write(_reply(head[1], answers[head[1]]))
                await writer.drain()
        except asyncio.IncompleteReadError:
            writer.close()

    async def run():
        server = await asyncio.start_server(handler, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        monkeypatch.setattr(samsung_mdc, "PORT", port)
        async with server:
            return await samsung_mdc.query("127.0.0.1", 1)

    info = asyncio.run(run())
    assert info.power_on is True
    assert (info.serial, info.model, info.temperature_c) == ("SN-QM55", "QM55C", 38)
