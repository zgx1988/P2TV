"""Core network server for 骆驼投屏 (Camel Cast): UDP discovery, TCP video/control, TCP audio."""

from __future__ import annotations

import dataclasses
import json
import os
import queue
import socket
import threading
import time
from typing import Any, Callable, Optional

from audio_capture import AudioCapturer
from capture import ScreenCapturer
from protocol import (
    APP_ID,
    DISCOVER_REQUEST,
    HTTP_UPDATE_PORT,
    PROTOCOL_VERSION,
    TCP_AUDIO_PORT,
    TCP_VIDEO_PORT,
    UDP_DISCOVERY_PORT,
    get_broadcast_addresses,
    get_hostname,
    get_local_ips,
    pack_heartbeat_frame,
    pack_status_frame,
)
from update_server import UpdateHttpServer, public_apk_info
from virtual_display import MonitorInfo, detect_virtual_display_drivers

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")


@dataclasses.dataclass
class ClientSession:
    """Represents a connected Android client socket."""

    client_id: int
    addr: tuple[str, int]
    sock: socket.socket
    device_name: str = "安卓设备"
    connected_at: float = dataclasses.field(default_factory=time.time)
    frames_sent: int = 0
    bytes_sent: int = 0
    latest_frame: Optional[bytes] = None
    frame_cond: threading.Condition = dataclasses.field(default_factory=threading.Condition)
    control_queue: queue.Queue = dataclasses.field(default_factory=queue.Queue)
    closed: bool = False


@dataclasses.dataclass
class AudioSession:
    """Represents a connected Android audio stream socket."""

    addr: tuple[str, int]
    sock: socket.socket
    audio_queue: queue.Queue = dataclasses.field(default_factory=lambda: queue.Queue(maxsize=25))
    closed: bool = False


class CamelCastServer:
    """Coordinates auto-discovery, video streaming, audio loopback, and client controls."""

    def __init__(
        self,
        on_log: Optional[Callable[[str], None]] = None,
        on_state_change: Optional[Callable[[dict[str, Any]], None]] = None,
    ) -> None:
        self._on_log = on_log or (lambda msg: None)
        self._on_state_change = on_state_change or (lambda state: None)

        cfg = self._load_config()
        self._mode: str = cfg.get("mode", "mirror")
        self._monitor_index: int = int(cfg.get("monitor_index", 1))
        self._fps: int = int(cfg.get("fps", 30))
        self._max_width: int = int(cfg.get("max_width", 1280))
        self._jpeg_quality: int = int(cfg.get("jpeg_quality", 75))
        self._audio_enabled: bool = bool(cfg.get("audio_enabled", True))
        self._server_name: str = cfg.get("server_name", get_hostname())

        self._running = False
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._next_client_id = 1
        self._video_clients: dict[int, ClientSession] = {}
        self._audio_clients: list[AudioSession] = []

        self._video_sock: Optional[socket.socket] = None
        self._audio_sock: Optional[socket.socket] = None
        self._udp_sock: Optional[socket.socket] = None
        self._update_http = UpdateHttpServer(port=HTTP_UPDATE_PORT)

        self._capturer = ScreenCapturer(
            on_frame=self._broadcast_video_frame,
            mode=self._mode,
            monitor_index=self._monitor_index,
            fps=self._fps,
            max_width=self._max_width,
            jpeg_quality=self._jpeg_quality,
            should_capture=self.has_video_clients,
        )
        self._audio_capturer = AudioCapturer(
            on_audio=self._broadcast_audio_frame,
            enabled=self._audio_enabled,
            should_capture=self.has_audio_clients,
        )
        self._virtual_drivers: list[str] = []

    def _load_config(self) -> dict[str, Any]:
        if os.path.exists(CONFIG_PATH):
            try:
                with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def _save_config(self) -> None:
        data = {
            "mode": self._mode,
            "monitor_index": self._monitor_index,
            "fps": self._fps,
            "max_width": self._max_width,
            "jpeg_quality": self._jpeg_quality,
            "audio_enabled": self._audio_enabled,
            "server_name": self._server_name,
        }
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _log(self, message: str) -> None:
        self._on_log(message)

    def has_video_clients(self) -> bool:
        with self._lock:
            return len(self._video_clients) > 0

    def has_audio_clients(self) -> bool:
        with self._lock:
            return len(self._audio_clients) > 0

    @property
    def monitors(self) -> list[MonitorInfo]:
        return self._capturer.monitors

    @property
    def virtual_drivers(self) -> list[str]:
        return list(self._virtual_drivers)

    def get_status_dict(self) -> dict[str, Any]:
        active = self._capturer.active_monitor
        out_w, out_h = self._capturer.output_size
        with self._lock:
            clients_info = [
                {
                    "id": c.client_id,
                    "name": c.device_name,
                    "ip": c.addr[0],
                    "frames_sent": c.frames_sent,
                    "bytes_sent": c.bytes_sent,
                }
                for c in self._video_clients.values()
            ]
        return {
            "app": APP_ID,
            "version": PROTOCOL_VERSION,
            "name": self._server_name,
            "ips": get_local_ips(),
            "ip": get_local_ips()[0],
            "udp_port": UDP_DISCOVERY_PORT,
            "tcp_port": TCP_VIDEO_PORT,
            "audio_port": TCP_AUDIO_PORT,
            "update_port": HTTP_UPDATE_PORT,
            "apk_update": public_apk_info(),
            "mode": self._mode,
            "monitor_index": active.index,
            "monitors": [m.to_dict() for m in self._capturer.monitors],
            "monitor_count": len(self._capturer.monitors),
            "width": out_w,
            "height": out_h,
            "fps": self._fps,
            "actual_fps": round(self._capturer.actual_fps, 1),
            "max_width": self._max_width,
            "jpeg_quality": self._jpeg_quality,
            "audio_enabled": self._audio_enabled,
            "audio_active": self._audio_capturer.active,
            "audio_device": self._audio_capturer.device_name,
            "audio_error": self._audio_capturer.last_error,
            "clients": clients_info,
            "client_count": len(clients_info),
            "running": self._running,
            "virtual_drivers": self._virtual_drivers,
        }

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._stop_event.clear()

        self._virtual_drivers = detect_virtual_display_drivers()
        self._capturer.refresh_monitors()

        self._video_sock = self._create_tcp_listener(TCP_VIDEO_PORT)
        self._audio_sock = self._create_tcp_listener(TCP_AUDIO_PORT)
        self._udp_sock = self._create_udp_socket()

        self._capturer.start()
        self._audio_capturer.start()
        self._update_http.start()

        threading.Thread(target=self._accept_video_loop, name="VideoAccept", daemon=True).start()
        threading.Thread(target=self._accept_audio_loop, name="AudioAccept", daemon=True).start()
        threading.Thread(target=self._udp_discovery_loop, name="UDPDiscovery", daemon=True).start()
        threading.Thread(target=self._udp_beacon_loop, name="UDPBeacon", daemon=True).start()
        threading.Thread(target=self._status_heartbeat_loop, name="StatusHeartbeat", daemon=True).start()

        ips = ", ".join(get_local_ips())
        apk_info = public_apk_info()
        self._log(f"服务已自动启动，等待安卓端连接... 本机IP: {ips}")
        self._log(
            f"端口: 发现 UDP {UDP_DISCOVERY_PORT} | 画面 TCP {TCP_VIDEO_PORT} | 音频 TCP {TCP_AUDIO_PORT} | 升级 HTTP {HTTP_UPDATE_PORT}"
        )
        if apk_info.get("apk_exists"):
            self._log(f"安卓安装包已就绪: v{apk_info['version_name']} (code {apk_info['version_code']})，客户端连接后可自动检测升级")
        self._on_state_change(self.get_status_dict())

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self._stop_event.set()

        self._capturer.stop()
        self._audio_capturer.stop()
        self._update_http.stop()

        for s in (self._video_sock, self._audio_sock, self._udp_sock):
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass

        with self._lock:
            for c in list(self._video_clients.values()):
                self._close_video_client_locked(c)
            for a in list(self._audio_clients):
                a.closed = True
                try:
                    a.sock.close()
                except Exception:
                    pass
            self._audio_clients.clear()

        self._log("服务已停止。")
        self._on_state_change(self.get_status_dict())

    def refresh_monitors(self) -> list[MonitorInfo]:
        mons = self._capturer.refresh_monitors()
        self._virtual_drivers = detect_virtual_display_drivers()
        self._push_status_to_clients()
        self._on_state_change(self.get_status_dict())
        return mons

    def update_settings(
        self,
        *,
        mode: Optional[str] = None,
        monitor_index: Optional[int] = None,
        fps: Optional[int] = None,
        max_width: Optional[int] = None,
        jpeg_quality: Optional[int] = None,
        audio_enabled: Optional[bool] = None,
        server_name: Optional[str] = None,
    ) -> None:
        if mode is not None and mode in ("mirror", "extend"):
            self._mode = mode
        if monitor_index is not None:
            self._monitor_index = int(monitor_index)
        if fps is not None:
            self._fps = max(5, min(60, int(fps)))
        if max_width is not None:
            self._max_width = int(max_width)
        if jpeg_quality is not None:
            self._jpeg_quality = max(25, min(95, int(jpeg_quality)))
        if audio_enabled is not None:
            self._audio_enabled = bool(audio_enabled)
            self._audio_capturer.set_enabled(self._audio_enabled)
        if server_name is not None and server_name.strip():
            self._server_name = server_name.strip()[:32]

        self._capturer.configure(
            mode=self._mode,
            monitor_index=self._monitor_index,
            fps=self._fps,
            max_width=self._max_width,
            jpeg_quality=self._jpeg_quality,
        )
        self._save_config()
        self._push_status_to_clients()
        self._on_state_change(self.get_status_dict())

    def _create_tcp_listener(self, port: int) -> socket.socket:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", port))
        sock.listen(16)
        sock.settimeout(1.0)
        return sock

    def _create_udp_socket(self) -> socket.socket:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("0.0.0.0", UDP_DISCOVERY_PORT))
        sock.settimeout(1.0)
        return sock

    def _build_beacon_bytes(self) -> bytes:
        active = self._capturer.active_monitor
        apk_info = public_apk_info()
        payload = {
            "app": APP_ID,
            "version": PROTOCOL_VERSION,
            "name": self._server_name,
            "ip": get_local_ips()[0],
            "ips": get_local_ips(),
            "tcp_port": TCP_VIDEO_PORT,
            "audio_port": TCP_AUDIO_PORT,
            "update_port": HTTP_UPDATE_PORT,
            "apk_version_code": apk_info["version_code"],
            "apk_version_name": apk_info["version_name"],
            "mode": self._mode,
            "width": active.width,
            "height": active.height,
            "fps": self._fps,
            "monitor_count": len(self._capturer.monitors),
            "audio_enabled": self._audio_enabled,
        }
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def _udp_beacon_loop(self) -> None:
        while not self._stop_event.is_set():
            if self._udp_sock is None:
                break
            data = self._build_beacon_bytes()
            for bcast in get_broadcast_addresses():
                try:
                    self._udp_sock.sendto(data, (bcast, UDP_DISCOVERY_PORT))
                except OSError:
                    pass
            self._stop_event.wait(1.0)

    def _udp_discovery_loop(self) -> None:
        while not self._stop_event.is_set():
            if self._udp_sock is None:
                break
            try:
                data, addr = self._udp_sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            if data.startswith(DISCOVER_REQUEST):
                try:
                    self._udp_sock.sendto(self._build_beacon_bytes(), addr)
                except OSError:
                    pass

    def _accept_video_loop(self) -> None:
        while not self._stop_event.is_set():
            if self._video_sock is None:
                break
            try:
                conn, addr = self._video_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                conn.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 512 * 1024)
            except OSError:
                pass
            with self._lock:
                cid = self._next_client_id
                self._next_client_id += 1
                session = ClientSession(client_id=cid, addr=addr, sock=conn)
                self._video_clients[cid] = session
            self._log(f"安卓端已连接: {addr[0]}:{addr[1]}，自动开始投屏！")
            session.control_queue.put(pack_status_frame(self.get_status_dict()))
            threading.Thread(
                target=self._video_send_worker, args=(session,), name=f"VideoSend-{cid}", daemon=True
            ).start()
            threading.Thread(
                target=self._video_recv_worker, args=(session,), name=f"VideoRecv-{cid}", daemon=True
            ).start()
            self._on_state_change(self.get_status_dict())

    def _video_send_worker(self, session: ClientSession) -> None:
        try:
            while not self._stop_event.is_set() and not session.closed:
                # Drain queued status/control packets first.
                while True:
                    try:
                        ctrl_pkt = session.control_queue.get_nowait()
                        session.sock.sendall(ctrl_pkt)
                    except queue.Empty:
                        break

                pkt: Optional[bytes] = None
                with session.frame_cond:
                    if session.latest_frame is None and session.control_queue.empty() and not session.closed:
                        session.frame_cond.wait(timeout=0.5)
                    if session.latest_frame is not None:
                        pkt = session.latest_frame
                        session.latest_frame = None

                if pkt is not None:
                    session.sock.sendall(pkt)
                    session.frames_sent += 1
                    session.bytes_sent += len(pkt)
        except OSError:
            pass
        finally:
            self._remove_video_client(session)

    def _video_recv_worker(self, session: ClientSession) -> None:
        """Read optional newline-delimited JSON control commands from Android."""
        buf = bytearray()
        session.sock.settimeout(2.0)
        try:
            while not self._stop_event.is_set() and not session.closed:
                try:
                    chunk = session.sock.recv(4096)
                except socket.timeout:
                    continue
                if not chunk:
                    break
                buf.extend(chunk)
                while b"\n" in buf:
                    raw_line, _, rest = buf.partition(b"\n")
                    buf = bytearray(rest)
                    line = raw_line.decode("utf-8", errors="ignore").strip()
                    if not line:
                        continue
                    self._handle_client_command(session, line)
        except OSError:
            pass
        finally:
            self._remove_video_client(session)

    def _handle_client_command(self, session: ClientSession, line: str) -> None:
        try:
            cmd = json.loads(line)
        except json.JSONDecodeError:
            return
        action = cmd.get("cmd", "")
        if action == "hello":
            name = str(cmd.get("device_name", "")).strip()
            if name:
                session.device_name = name[:40]
                self._log(f"设备识别: {session.device_name} ({session.addr[0]})")
                self._on_state_change(self.get_status_dict())
        elif action == "set_mode":
            new_mode = str(cmd.get("mode", "mirror"))
            if new_mode in ("mirror", "extend"):
                self._log(f"客户端切换投屏模式: {'副屏扩展' if new_mode == 'extend' else '镜像主屏'}")
                self.update_settings(mode=new_mode)
        elif action == "set_audio":
            enabled = bool(cmd.get("enabled", True))
            self.update_settings(audio_enabled=enabled)
        elif action == "refresh_monitors":
            self.refresh_monitors()
        elif action == "ping":
            session.control_queue.put(pack_heartbeat_frame())

    def _accept_audio_loop(self) -> None:
        while not self._stop_event.is_set():
            if self._audio_sock is None:
                break
            try:
                conn, addr = self._audio_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
            session = AudioSession(addr=addr, sock=conn)
            with self._lock:
                self._audio_clients.append(session)
            threading.Thread(
                target=self._audio_send_worker, args=(session,), name="AudioSend", daemon=True
            ).start()

    def _audio_send_worker(self, session: AudioSession) -> None:
        try:
            while not self._stop_event.is_set() and not session.closed:
                try:
                    pkt = session.audio_queue.get(timeout=0.5)
                except queue.Empty:
                    continue
                session.sock.sendall(pkt)
        except OSError:
            pass
        finally:
            session.closed = True
            try:
                session.sock.close()
            except Exception:
                pass
            with self._lock:
                if session in self._audio_clients:
                    self._audio_clients.remove(session)

    def _broadcast_video_frame(self, packet: bytes, width: int, height: int) -> None:
        with self._lock:
            clients = list(self._video_clients.values())
        for c in clients:
            with c.frame_cond:
                c.latest_frame = packet
                c.frame_cond.notify()

    def _broadcast_audio_frame(self, packet: bytes) -> None:
        with self._lock:
            clients = list(self._audio_clients)
        for a in clients:
            if a.closed:
                continue
            try:
                a.audio_queue.put_nowait(packet)
            except queue.Full:
                # Drop oldest audio packet to preserve real-time low latency.
                try:
                    a.audio_queue.get_nowait()
                    a.audio_queue.put_nowait(packet)
                except Exception:
                    pass

    def _push_status_to_clients(self) -> None:
        pkt = pack_status_frame(self.get_status_dict())
        with self._lock:
            clients = list(self._video_clients.values())
        for c in clients:
            c.control_queue.put(pkt)
            with c.frame_cond:
                c.frame_cond.notify()

    def _status_heartbeat_loop(self) -> None:
        while not self._stop_event.is_set():
            if self.has_video_clients():
                self._push_status_to_clients()
            self._on_state_change(self.get_status_dict())
            self._stop_event.wait(2.0)

    def _close_video_client_locked(self, session: ClientSession) -> None:
        if session.closed:
            return
        session.closed = True
        with session.frame_cond:
            session.frame_cond.notify_all()
        try:
            session.sock.close()
        except Exception:
            pass
        self._video_clients.pop(session.client_id, None)

    def _remove_video_client(self, session: ClientSession) -> None:
        removed = False
        with self._lock:
            if session.client_id in self._video_clients:
                self._close_video_client_locked(session)
                removed = True
        if removed:
            self._log(f"设备已断开: {session.device_name} ({session.addr[0]})")
            self._on_state_change(self.get_status_dict())
