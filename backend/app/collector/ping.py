import asyncio
import shutil


async def ping(ip: str, timeout: float = 2.0) -> bool:
    """ICMP-Ping ueber das System-ping. Ohne ping-Programm wird False geliefert."""
    if not ip or shutil.which("ping") is None:
        return False
    proc = await asyncio.create_subprocess_exec(
        "ping", "-c", "1", "-W", str(int(max(1, timeout))), ip,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    try:
        return await asyncio.wait_for(proc.wait(), timeout + 2) == 0
    except asyncio.TimeoutError:
        proc.kill()
        return False


async def tcp_open(ip: str, port: int, timeout: float = 3.0) -> bool:
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout)
    except (OSError, asyncio.TimeoutError):
        return False
    writer.close()
    try:
        await writer.wait_closed()
    except OSError:
        pass
    return True
