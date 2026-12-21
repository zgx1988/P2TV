"""Display detection and virtual secondary display helper for Windows."""

from __future__ import annotations

import dataclasses
import os
import subprocess
import sys
from typing import List


@dataclasses.dataclass
class MonitorInfo:
    """Represents a physical or virtual display monitor."""

    index: int  # 1-based index matching mss.monitors[index]
    left: int
    top: int
    width: int
    height: int
    is_primary: bool
    name: str
    is_virtual_hint: bool = False

    @property
    def label(self) -> str:
        tags = []
        if self.is_primary:
            tags.append("主屏")
        else:
            tags.append("副屏")
        if self.is_virtual_hint:
            tags.append("虚拟")
        tag_str = "/".join(tags)
        return f"显示器 {self.index} ({tag_str}) — {self.width}×{self.height} @ ({self.left},{self.top})"

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "left": self.left,
            "top": self.top,
            "width": self.width,
            "height": self.height,
            "is_primary": self.is_primary,
            "name": self.name,
            "is_virtual_hint": self.is_virtual_hint,
            "label": self.label,
        }


VIRTUAL_KEYWORDS = (
    "idd",
    "virtual",
    "indirect",
    "spacedesk",
    "parsec",
    "amyuni",
    "usbmmidd",
    "mtt",
    "meta",
)


def list_monitors() -> List[MonitorInfo]:
    """Enumerate all active displays using mss."""
    import mss

    monitors: List[MonitorInfo] = []
    with mss.MSS() as sct:
        # sct.monitors[0] is the virtual bounding box of all monitors combined.
        for idx, mon in enumerate(sct.monitors[1:], start=1):
            raw_name = str(mon.get("name", f"Display {idx}"))
            uid = str(mon.get("unique_id", ""))
            is_primary = bool(mon.get("is_primary", idx == 1))
            haystack = (raw_name + " " + uid).lower()
            is_virtual = any(k in haystack for k in VIRTUAL_KEYWORDS)
            monitors.append(
                MonitorInfo(
                    index=idx,
                    left=int(mon["left"]),
                    top=int(mon["top"]),
                    width=int(mon["width"]),
                    height=int(mon["height"]),
                    is_primary=is_primary,
                    name=raw_name,
                    is_virtual_hint=is_virtual,
                )
            )

    if monitors and not any(m.is_primary for m in monitors):
        monitors[0].is_primary = True
    return monitors


def pick_monitor_for_mode(monitors: List[MonitorInfo], mode: str, preferred_index: int = 1) -> MonitorInfo:
    """Pick the best monitor for 'mirror' or 'extend' mode."""
    if not monitors:
        return MonitorInfo(1, 0, 0, 1920, 1080, True, "Fallback Display")

    if mode == "extend":
        # Prefer a secondary virtual monitor, else any non-primary monitor.
        secondary_virtual = [m for m in monitors if not m.is_primary and m.is_virtual_hint]
        if secondary_virtual:
            return secondary_virtual[0]
        secondary = [m for m in monitors if not m.is_primary]
        if secondary:
            for m in secondary:
                if m.index == preferred_index:
                    return m
            return secondary[0]
        # Only one monitor exists — fall back to primary cleanly.
        return monitors[0]

    # Mirror mode: honor preferred index if valid, otherwise primary monitor.
    for m in monitors:
        if m.index == preferred_index:
            return m
    for m in monitors:
        if m.is_primary:
            return m
    return monitors[0]


def detect_virtual_display_drivers() -> list[str]:
    """Query Windows PnP display adapters for common virtual display drivers."""
    if sys.platform != "win32":
        return []
    found: list[str] = []
    try:
        ps = (
            "Get-PnpDevice -Class Display -Status OK -ErrorAction SilentlyContinue | "
            "Select-Object -ExpandProperty FriendlyName"
        )
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps],
            stderr=subprocess.DEVNULL,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        ).decode("utf-8", errors="ignore")
        for line in out.splitlines():
            name = line.strip()
            if name and any(k in name.lower() for k in VIRTUAL_KEYWORDS):
                found.append(name)
    except Exception:
        pass
    return found


def open_display_settings() -> None:
    """Open Windows Display Settings so the user can arrange extended monitors."""
    if sys.platform == "win32":
        os.startfile("ms-settings:display")


def add_firewall_rules() -> tuple[bool, str]:
    """Attempt to add Windows Firewall inbound rules for Camel Cast ports."""
    if sys.platform != "win32":
        return False, "仅支持 Windows 系统"
    rules = [
        ("CamelCast UDP Discovery", "UDP", "19820"),
        ("CamelCast TCP Video", "TCP", "19821"),
        ("CamelCast TCP Audio", "TCP", "19822"),
        ("CamelCast HTTP Update", "TCP", "19823"),
    ]
    cmds = []
    for name, proto, port in rules:
        cmds.append(
            f'netsh advfirewall firewall delete rule name="{name}" >nul 2>&1 & '
            f'netsh advfirewall firewall add rule name="{name}" dir=in action=allow '
            f'protocol={proto} localport={port} profile=private,domain'
        )
    full_cmd = " & ".join(cmds)
    try:
        res = subprocess.run(
            ["cmd", "/c", full_cmd],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
        if res.returncode == 0:
            return True, "防火墙放行规则已添加 (UDP 19820, TCP 19821-19822)"
        return False, "添加防火墙规则需要管理员权限，请右键以管理员身份运行本程序。"
    except Exception as exc:
        return False, f"添加防火墙规则失败: {exc}"
