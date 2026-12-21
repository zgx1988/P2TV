"""Protocol constants and framing helpers for 骆驼投屏 (Camel Cast)."""

from __future__ import annotations

import json
import socket
import struct
from typing import Any, Tuple

APP_ID = "camel_cast"
APP_NAME = "骆驼投屏"
PROTOCOL_VERSION = "1.0"

# Network ports
UDP_DISCOVERY_PORT = 19820
TCP_VIDEO_PORT = 19821
TCP_AUDIO_PORT = 19822

# Discovery magic
DISCOVER_REQUEST = b"CAMEL_DISCOVER_V1"

# Video/control stream frame types (Server -> Client)
FRAME_JPEG = 0x01
FRAME_HEARTBEAT = 0x02
FRAME_STATUS = 0x10

# Frame header: uint32 payload_len, uint8 frame_type, uint32 width, uint32 height (13 bytes)
VIDEO_HEADER_STRUCT = struct.Struct(">IBII")

# Audio header: uint32 sample_rate, uint8 channels, uint32 pcm_len (9 bytes)
AUDIO_HEADER_STRUCT = struct.Struct(">IBI")

# Default audio format
DEFAULT_AUDIO_SAMPLE_RATE = 48000
DEFAULT_AUDIO_CHANNELS = 2
AUDIO_CHUNK_FRAMES = 960  # 20ms at 48kHz


def pack_video_frame(frame_type: int, payload: bytes, width: int = 0, height: int = 0) -> bytes:
    """Pack a framed video/control packet for TCP transmission."""
    header = VIDEO_HEADER_STRUCT.pack(len(payload), frame_type, width, height)
    return header + payload


def pack_status_frame(status: dict[str, Any]) -> bytes:
    """Pack a JSON status frame."""
    payload = json.dumps(status, ensure_ascii=False).encode("utf-8")
    return pack_video_frame(FRAME_STATUS, payload, 0, 0)


def pack_heartbeat_frame() -> bytes:
    """Pack a lightweight keepalive frame."""
    return pack_video_frame(FRAME_HEARTBEAT, b"", 0, 0)


def pack_audio_frame(sample_rate: int, channels: int, pcm_bytes: bytes) -> bytes:
    """Pack raw signed 16-bit little-endian PCM audio for TCP transmission."""
    return AUDIO_HEADER_STRUCT.pack(sample_rate, channels, len(pcm_bytes)) + pcm_bytes


def recv_exact(sock: socket.socket, n: int) -> bytes | None:
    """Receive exactly n bytes from a TCP socket, or return None on EOF."""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def _is_rfc1918_lan(ip: str) -> bool:
    parts = ip.split(".")
    if len(parts) != 4:
        return False
    try:
        a, b = int(parts[0]), int(parts[1])
    except ValueError:
        return False
    return a == 10 or (a == 192 and b == 168) or (a == 172 and 16 <= b <= 31)


def get_local_ips() -> list[str]:
    """Return candidate LAN IPv4 addresses prioritizing real RFC1918 LAN IPs."""
    ips: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            primary = s.getsockname()[0]
            if primary and not primary.startswith("127."):
                ips.append(primary)
    except OSError:
        pass

    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass

    if not ips:
        return ["127.0.0.1"]

    # Prefer private LAN addresses (192.168.x.x / 10.x.x.x / 172.16-31.x.x) over TUN/VPN adapters (e.g. 198.18.x.x).
    ips.sort(key=lambda ip: (0 if _is_rfc1918_lan(ip) else 1, 0 if ip.startswith("192.168.") else 1))
    return ips


def get_broadcast_addresses() -> list[str]:
    """Compute likely subnet broadcast addresses alongside 255.255.255.255."""
    addrs = ["255.255.255.255"]
    for ip in get_local_ips():
        parts = ip.split(".")
        if len(parts) == 4 and not ip.startswith("127."):
            bcast = f"{parts[0]}.{parts[1]}.{parts[2]}.255"
            if bcast not in addrs:
                addrs.append(bcast)
    return addrs


def get_hostname() -> str:
    try:
        return socket.gethostname() or "Windows-PC"
    except OSError:
        return "Windows-PC"


def clamp_dimensions(width: int, height: int, max_width: int) -> Tuple[int, int]:
    """Scale (width, height) down proportionally if width exceeds max_width."""
    if max_width <= 0 or width <= max_width:
        return width, height
    scale = max_width / float(width)
    new_w = max(2, int(round(width * scale / 2.0)) * 2)
    new_h = max(2, int(round(height * scale / 2.0)) * 2)
    return new_w, new_h
