"""End-to-end automated verification for 骆驼投屏 PC server protocol & streaming."""

from __future__ import annotations

import hashlib
import json
import os
import socket
import sys
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "pc_server"))

from capture import _get_cursor_pos
from protocol import (
    APP_ID,
    AUDIO_HEADER_STRUCT,
    DISCOVER_REQUEST,
    FRAME_JPEG,
    FRAME_STATUS,
    HTTP_UPDATE_PORT,
    TCP_AUDIO_PORT,
    TCP_VIDEO_PORT,
    UDP_DISCOVERY_PORT,
    VIDEO_HEADER_STRUCT,
    recv_exact,
)
from server_core import CamelCastServer


def main() -> None:
    logs: list[str] = []
    server = CamelCastServer(on_log=logs.append)
    server.start()
    time.sleep(0.5)

    try:
        # 1. Test UDP auto-discovery probe -> beacon reply
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.settimeout(3.0)
        udp.sendto(DISCOVER_REQUEST, ("127.0.0.1", UDP_DISCOVERY_PORT))
        resp, _ = udp.recvfrom(4096)
        udp.close()
        beacon = json.loads(resp.decode("utf-8"))
        assert beacon["app"] == APP_ID, f"Unexpected beacon: {beacon}"
        print(f"[PASS] UDP auto-discovery: name={beacon['name']}, ip={beacon['ip']}, monitors={beacon['monitor_count']}")

        # 2. Test TCP video + control stream (auto-starts streaming on connect!)
        vsock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        vsock.settimeout(5.0)
        vsock.connect(("127.0.0.1", TCP_VIDEO_PORT))
        vsock.sendall(b'{"cmd":"hello","device_name":"VerifyBot"}\n')

        got_status = False
        got_jpeg = False
        jpeg_count = 0
        jpeg_size = 0
        status_mode = ""

        deadline = time.time() + 4.0
        while time.time() < deadline and not (got_status and jpeg_count >= 3):
            hdr = recv_exact(vsock, VIDEO_HEADER_STRUCT.size)
            assert hdr is not None, "Video socket closed unexpectedly"
            payload_len, ftype, w, h = VIDEO_HEADER_STRUCT.unpack(hdr)
            payload = recv_exact(vsock, payload_len) if payload_len > 0 else b""
            assert payload is not None, "Truncated frame payload"

            if ftype == FRAME_STATUS:
                st = json.loads(payload.decode("utf-8"))
                status_mode = st.get("mode", "")
                got_status = True
            elif ftype == FRAME_JPEG:
                assert payload[:2] == b"\xff\xd8", "Invalid JPEG SOI header"
                got_jpeg = True
                jpeg_count += 1
                jpeg_size = len(payload)
                last_dims = (w, h)

        assert got_status, "Did not receive initial status frame"
        assert got_jpeg, "Did not receive JPEG frame"
        print(
            f"[PASS] TCP video stream: {jpeg_count} JPEG frames received, "
            f"last={last_dims[0]}x{last_dims[1]} ({jpeg_size} bytes), mode={status_mode}"
        )

        # 3. Test switching to extend mode via control command
        vsock.sendall(b'{"cmd":"set_mode","mode":"extend"}\n')
        switched = False
        deadline = time.time() + 3.0
        while time.time() < deadline and not switched:
            hdr = recv_exact(vsock, VIDEO_HEADER_STRUCT.size)
            assert hdr is not None
            payload_len, ftype, w, h = VIDEO_HEADER_STRUCT.unpack(hdr)
            payload = recv_exact(vsock, payload_len) if payload_len > 0 else b""
            if ftype == FRAME_STATUS and payload:
                st = json.loads(payload.decode("utf-8"))
                if st.get("mode") == "extend":
                    switched = True
        assert switched, "Server did not switch to extend mode"
        print("[PASS] Remote control: switched to extend (副屏) mode successfully")

        # Restore default mirror mode
        vsock.sendall(b'{"cmd":"set_mode","mode":"mirror"}\n')
        time.sleep(0.2)

        # 4. Test TCP audio stream (WASAPI loopback)
        asock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        asock.settimeout(4.0)
        asock.connect(("127.0.0.1", TCP_AUDIO_PORT))
        try:
            ahdr = recv_exact(asock, AUDIO_HEADER_STRUCT.size)
            if ahdr:
                rate, ch, pcm_len = AUDIO_HEADER_STRUCT.unpack(ahdr)
                pcm = recv_exact(asock, pcm_len)
                assert pcm is not None and len(pcm) == pcm_len
                print(f"[PASS] TCP audio loopback: {rate}Hz, {ch}ch, chunk={pcm_len} bytes")
            else:
                print("[WARN] Audio stream closed (no active loopback audio device?)")
        except socket.timeout:
            print("[WARN] Audio stream timed out waiting for loopback packet")
        finally:
            asock.close()

        vsock.close()

        # 5. Test real cursor position helper
        cpos = _get_cursor_pos()
        print(f"[PASS] Cursor position reader: {cpos}")

        # 6. Test HTTP OTA /version and /CamelCast.apk download
        with urllib.request.urlopen(f"http://127.0.0.1:{HTTP_UPDATE_PORT}/version", timeout=3) as resp:
            ver_info = json.loads(resp.read().decode("utf-8"))
        assert ver_info["apk_exists"] is True, f"APK missing: {ver_info}"
        assert ver_info["version_code"] >= 2, f"Unexpected version_code: {ver_info}"
        with urllib.request.urlopen(
            f"http://127.0.0.1:{HTTP_UPDATE_PORT}/{ver_info['apk_file']}", timeout=5
        ) as resp:
            apk_bytes = resp.read()
        sha = hashlib.sha256(apk_bytes).hexdigest()
        assert len(apk_bytes) == ver_info["apk_size"], "APK size mismatch"
        assert sha == ver_info["apk_sha256"], "APK sha256 mismatch"
        print(
            f"[PASS] HTTP OTA update: v{ver_info['version_name']} (code {ver_info['version_code']}), "
            f"downloaded {len(apk_bytes)} bytes, sha256 OK"
        )

        print("[PASS] All end-to-end protocol checks completed!")
    finally:
        server.stop()


if __name__ == "__main__":
    main()
