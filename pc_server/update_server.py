"""Lightweight HTTP server for Android client version check and APK OTA download."""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from protocol import HTTP_UPDATE_PORT

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANDROID_DIR = os.path.join(ROOT_DIR, "android_client")
VERSION_JSON_PATH = os.path.join(ANDROID_DIR, "version.json")
MANIFEST_PATH = os.path.join(ANDROID_DIR, "AndroidManifest.xml")


def read_apk_metadata() -> dict[str, Any]:
    """Read latest Android client version info from version.json and/or AndroidManifest.xml."""
    version_code = 1
    version_name = "1.0"
    apk_file = "CamelCast.apk"
    changelog = ""

    if os.path.exists(VERSION_JSON_PATH):
        try:
            with open(VERSION_JSON_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            version_code = int(data.get("version_code", version_code))
            version_name = str(data.get("version_name", version_name))
            apk_file = str(data.get("apk_file", apk_file))
            changelog = str(data.get("changelog", ""))
        except Exception:
            pass
    elif os.path.exists(MANIFEST_PATH):
        try:
            with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
                xml = f.read()
            m_code = re.search(r'android:versionCode="(\d+)"', xml)
            m_name = re.search(r'android:versionName="([^"]+)"', xml)
            if m_code:
                version_code = int(m_code.group(1))
            if m_name:
                version_name = m_name.group(1)
        except Exception:
            pass

    apk_path = os.path.join(ANDROID_DIR, apk_file)
    apk_exists = os.path.isfile(apk_path)
    apk_size = os.path.getsize(apk_path) if apk_exists else 0
    apk_sha256 = ""
    if apk_exists:
        try:
            h = hashlib.sha256()
            with open(apk_path, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
            apk_sha256 = h.hexdigest()
        except Exception:
            pass

    return {
        "version_code": version_code,
        "version_name": version_name,
        "apk_file": apk_file,
        "apk_path": apk_path,
        "apk_exists": apk_exists,
        "apk_size": apk_size,
        "apk_sha256": apk_sha256,
        "changelog": changelog,
        "update_port": HTTP_UPDATE_PORT,
        "download_path": f"/{apk_file}",
    }


def public_apk_info() -> dict[str, Any]:
    """Return client-safe JSON version metadata (omits local disk path)."""
    meta = read_apk_metadata()
    return {
        "version_code": meta["version_code"],
        "version_name": meta["version_name"],
        "apk_file": meta["apk_file"],
        "apk_exists": meta["apk_exists"],
        "apk_size": meta["apk_size"],
        "apk_sha256": meta["apk_sha256"],
        "changelog": meta["changelog"],
        "update_port": meta["update_port"],
        "download_path": meta["download_path"],
    }


class UpdateHttpServer:
    """Serves GET /version and GET /CamelCast.apk on the LAN."""

    def __init__(self, port: int = HTTP_UPDATE_PORT) -> None:
        self._port = port
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._httpd is not None:
            return

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                path = self.path.split("?", 1)[0]
                if path in ("/version", "/version.json"):
                    payload = json.dumps(public_apk_info(), ensure_ascii=False).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(payload)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(payload)
                    return

                meta = read_apk_metadata()
                if path in ("/apk", "/download", f"/{meta['apk_file']}"):
                    apk_path = meta["apk_path"]
                    if not meta["apk_exists"]:
                        self.send_error(404, "APK not found")
                        return
                    try:
                        with open(apk_path, "rb") as f:
                            data = f.read()
                    except OSError:
                        self.send_error(500, "Failed to read APK")
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "application/vnd.android.package-archive")
                    self.send_header("Content-Disposition", f'attachment; filename="{meta["apk_file"]}"')
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                    return

                self.send_error(404, "Not Found")

        self._httpd = ThreadingHTTPServer(("0.0.0.0", self._port), Handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, name="UpdateHttpServer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None
        self._thread = None
