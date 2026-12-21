"""Desktop GUI for 骆驼投屏 (Camel Cast) Windows PC Server."""

from __future__ import annotations

import argparse
import os
import sys
import time
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk
from typing import Any

# Ensure local modules resolve cleanly regardless of working directory.
SERVER_DIR = os.path.dirname(os.path.abspath(__file__))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

from server_core import CamelCastServer
from virtual_display import add_firewall_rules, open_display_settings

BG_DARK = "#0F172A"
CARD_BG = "#1E293B"
BORDER = "#334155"
ACCENT = "#F59E0B"  # Camel warm amber
ACCENT_HOVER = "#D97706"
GREEN = "#10B981"
TEXT_PRIMARY = "#F8FAFC"
TEXT_MUTED = "#94A3B8"


class CamelCastApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("骆驼投屏 · 电脑服务器端")
        self.root.geometry("760x660")
        self.root.minsize(680, 580)
        self.root.configure(bg=BG_DARK)

        self.server = CamelCastServer(
            on_log=self._enqueue_log,
            on_state_change=self._enqueue_state,
        )

        self._mode_var = tk.StringVar(value=self.server.get_status_dict()["mode"])
        self._monitor_var = tk.StringVar()
        self._res_var = tk.StringVar(value=self._res_label(self.server.get_status_dict()["max_width"]))
        self._fps_var = tk.StringVar(value=str(self.server.get_status_dict()["fps"]))
        self._quality_var = tk.IntVar(value=self.server.get_status_dict()["jpeg_quality"])
        self._audio_var = tk.BooleanVar(value=self.server.get_status_dict()["audio_enabled"])
        self._monitor_map: dict[str, int] = {}

        self._build_ui()
        self._populate_monitors(self.server.get_status_dict()["monitors"], self.server.get_status_dict()["monitor_index"])

        # Auto-start immediately — no manual start button needed!
        self.server.start()
        self._update_ui_from_state(self.server.get_status_dict())

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    @staticmethod
    def _res_label(max_width: int) -> str:
        if max_width == 0:
            return "原画 (不缩放)"
        if max_width <= 960:
            return "流畅 (960p宽)"
        if max_width <= 1280:
            return "高清 (720p/1280宽)"
        if max_width <= 1920:
            return "超清 (1080p/1920宽)"
        return f"自定义 ({max_width})"

    @staticmethod
    def _res_value(label: str) -> int:
        if "原画" in label:
            return 0
        if "960" in label:
            return 960
        if "1280" in label:
            return 1280
        if "1920" in label:
            return 1920
        return 1280

    def _build_ui(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TCombobox", fieldbackground="#0F172A", background=CARD_BG, foreground=TEXT_PRIMARY)

        # Header
        header = tk.Frame(self.root, bg=CARD_BG, padx=20, pady=14)
        header.pack(fill="x")

        title_row = tk.Frame(header, bg=CARD_BG)
        title_row.pack(fill="x")

        tk.Label(
            title_row,
            text="🐪 骆驼投屏",
            font=("Microsoft YaHei UI", 18, "bold"),
            fg=ACCENT,
            bg=CARD_BG,
        ).pack(side="left")

        tk.Label(
            title_row,
            text="电脑服务器端 · 自动投屏版",
            font=("Microsoft YaHei UI", 10),
            fg=TEXT_MUTED,
            bg=CARD_BG,
        ).pack(side="left", padx=(10, 0), pady=(6, 0))

        self._status_badge = tk.Label(
            title_row,
            text="● 启动中...",
            font=("Microsoft YaHei UI", 10, "bold"),
            fg=ACCENT,
            bg="#332712",
            padx=12,
            pady=4,
        )
        self._status_badge.pack(side="right")

        self._conn_info_label = tk.Label(
            header,
            text="正在获取局域网地址...",
            font=("Microsoft YaHei UI", 9),
            fg=TEXT_MUTED,
            bg=CARD_BG,
            anchor="w",
        )
        self._conn_info_label.pack(fill="x", pady=(6, 0))

        # Body container
        body = tk.Frame(self.root, bg=BG_DARK, padx=16, pady=12)
        body.pack(fill="both", expand=True)

        # Card 1: Display Mode & Secondary Display
        mode_card = self._make_card(body, "显示模式与副屏设置")
        mode_row = tk.Frame(mode_card, bg=CARD_BG)
        mode_row.pack(fill="x", pady=(4, 8))

        tk.Radiobutton(
            mode_row,
            text="镜像模式（默认投主屏，单屏直接可用）",
            variable=self._mode_var,
            value="mirror",
            command=self._apply_settings,
            font=("Microsoft YaHei UI", 10),
            fg=TEXT_PRIMARY,
            bg=CARD_BG,
            selectcolor=BG_DARK,
            activebackground=CARD_BG,
            activeforeground=ACCENT,
        ).pack(side="left", padx=(0, 18))

        tk.Radiobutton(
            mode_row,
            text="副屏扩展模式（将安卓端作为第二块显示器）",
            variable=self._mode_var,
            value="extend",
            command=self._apply_settings,
            font=("Microsoft YaHei UI", 10),
            fg=TEXT_PRIMARY,
            bg=CARD_BG,
            selectcolor=BG_DARK,
            activebackground=CARD_BG,
            activeforeground=ACCENT,
        ).pack(side="left")

        mon_row = tk.Frame(mode_card, bg=CARD_BG)
        mon_row.pack(fill="x", pady=(0, 6))
        tk.Label(
            mon_row, text="投屏显示器:", font=("Microsoft YaHei UI", 9), fg=TEXT_MUTED, bg=CARD_BG
        ).pack(side="left")
        self._monitor_combo = ttk.Combobox(
            mon_row, textvariable=self._monitor_var, state="readonly", width=48
        )
        self._monitor_combo.pack(side="left", padx=8, fill="x", expand=True)
        self._monitor_combo.bind("<<ComboboxSelected>>", lambda e: self._apply_settings())

        self._make_btn(mon_row, "重新检测显示器", self._on_refresh_monitors).pack(side="left", padx=4)
        self._make_btn(mon_row, "系统显示设置", open_display_settings).pack(side="left", padx=4)

        self._extend_hint = tk.Label(
            mode_card,
            text="",
            font=("Microsoft YaHei UI", 9),
            fg=TEXT_MUTED,
            bg=CARD_BG,
            anchor="w",
            justify="left",
            wraplength=690,
        )
        self._extend_hint.pack(fill="x", pady=(2, 0))

        # Card 2: Quality & Audio
        opt_card = self._make_card(body, "画面与声音设置")
        grid = tk.Frame(opt_card, bg=CARD_BG)
        grid.pack(fill="x", pady=4)

        tk.Label(grid, text="清晰度:", font=("Microsoft YaHei UI", 9), fg=TEXT_MUTED, bg=CARD_BG).grid(
            row=0, column=0, sticky="w", padx=(0, 6)
        )
        res_combo = ttk.Combobox(
            grid,
            textvariable=self._res_var,
            values=["流畅 (960p宽)", "高清 (720p/1280宽)", "超清 (1080p/1920宽)", "原画 (不缩放)"],
            state="readonly",
            width=20,
        )
        res_combo.grid(row=0, column=1, sticky="w", padx=(0, 18))
        res_combo.bind("<<ComboboxSelected>>", lambda e: self._apply_settings())

        tk.Label(grid, text="帧率:", font=("Microsoft YaHei UI", 9), fg=TEXT_MUTED, bg=CARD_BG).grid(
            row=0, column=2, sticky="w", padx=(0, 6)
        )
        fps_combo = ttk.Combobox(
            grid, textvariable=self._fps_var, values=["15", "24", "30", "45", "60"], state="readonly", width=6
        )
        fps_combo.grid(row=0, column=3, sticky="w", padx=(0, 18))
        fps_combo.bind("<<ComboboxSelected>>", lambda e: self._apply_settings())

        tk.Label(grid, text="画质:", font=("Microsoft YaHei UI", 9), fg=TEXT_MUTED, bg=CARD_BG).grid(
            row=0, column=4, sticky="w", padx=(0, 6)
        )
        qual_scale = tk.Scale(
            grid,
            from_=40,
            to=95,
            orient="horizontal",
            variable=self._quality_var,
            command=lambda _: self._apply_settings(),
            bg=CARD_BG,
            fg=TEXT_PRIMARY,
            highlightthickness=0,
            troughcolor=BG_DARK,
            length=130,
        )
        qual_scale.grid(row=0, column=5, sticky="w")

        audio_row = tk.Frame(opt_card, bg=CARD_BG)
        audio_row.pack(fill="x", pady=(8, 0))
        tk.Checkbutton(
            audio_row,
            text="同步传输电脑系统声音（WASAPI 回环，连接后自动播放）",
            variable=self._audio_var,
            command=self._apply_settings,
            font=("Microsoft YaHei UI", 9),
            fg=TEXT_PRIMARY,
            bg=CARD_BG,
            selectcolor=BG_DARK,
            activebackground=CARD_BG,
            activeforeground=ACCENT,
        ).pack(side="left")

        self._audio_status_label = tk.Label(
            audio_row, text="", font=("Microsoft YaHei UI", 9), fg=TEXT_MUTED, bg=CARD_BG
        )
        self._audio_status_label.pack(side="right")

        # Card 3: Connected Devices & Actions
        dev_card = self._make_card(body, "已连接设备")
        dev_top = tk.Frame(dev_card, bg=CARD_BG)
        dev_top.pack(fill="x")
        self._devices_label = tk.Label(
            dev_top,
            text="暂无设备连接 — 打开同一局域网下的「骆驼投屏」安卓应用即可自动连接并开始投屏。",
            font=("Microsoft YaHei UI", 9),
            fg=TEXT_MUTED,
            bg=CARD_BG,
            anchor="w",
            justify="left",
        )
        self._devices_label.pack(side="left", fill="x", expand=True)
        self._make_btn(dev_top, "一键放行防火墙", self._on_firewall).pack(side="right", padx=(8, 0))

        # Card 4: Log
        log_card = self._make_card(body, "运行日志", expand=True)
        self._log_box = scrolledtext.ScrolledText(
            log_card,
            height=8,
            bg="#0B1120",
            fg="#CBD5E1",
            insertbackground=TEXT_PRIMARY,
            font=("Consolas", 9),
            relief="flat",
            state="disabled",
        )
        self._log_box.pack(fill="both", expand=True, pady=(4, 0))

    def _make_card(self, parent: tk.Widget, title: str, expand: bool = False) -> tk.Frame:
        frame = tk.Frame(parent, bg=CARD_BG, highlightbackground=BORDER, highlightthickness=1, padx=14, pady=10)
        frame.pack(fill="both" if expand else "x", expand=expand, pady=(0, 10))
        tk.Label(
            frame, text=title, font=("Microsoft YaHei UI", 10, "bold"), fg=TEXT_PRIMARY, bg=CARD_BG, anchor="w"
        ).pack(fill="x", pady=(0, 4))
        return frame

    def _make_btn(self, parent: tk.Widget, text: str, cmd) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=cmd,
            font=("Microsoft YaHei UI", 9),
            fg=TEXT_PRIMARY,
            bg="#334155",
            activebackground=ACCENT_HOVER,
            activeforeground=TEXT_PRIMARY,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
        )

    def _enqueue_log(self, msg: str) -> None:
        self.root.after(0, self._append_log, msg)

    def _enqueue_state(self, state: dict[str, Any]) -> None:
        self.root.after(0, self._update_ui_from_state, state)

    def _append_log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        self._log_box.configure(state="normal")
        self._log_box.insert("end", f"[{ts}] {msg}\n")
        self._log_box.see("end")
        self._log_box.configure(state="disabled")

    def _populate_monitors(self, monitors: list[dict[str, Any]], active_idx: int) -> None:
        self._monitor_map.clear()
        labels: list[str] = []
        selected = ""
        for m in monitors:
            lbl = m["label"]
            self._monitor_map[lbl] = int(m["index"])
            labels.append(lbl)
            if int(m["index"]) == active_idx:
                selected = lbl
        self._monitor_combo["values"] = labels
        if selected:
            self._monitor_var.set(selected)
        elif labels:
            self._monitor_var.set(labels[0])

    def _update_ui_from_state(self, state: dict[str, Any]) -> None:
        count = int(state.get("client_count", 0))
        if count > 0:
            self._status_badge.configure(
                text=f"● 投屏中 · {count} 台设备 ({state.get('actual_fps', 0)} FPS)",
                fg=GREEN,
                bg="#0F2D24",
            )
        else:
            self._status_badge.configure(
                text="● 自动等待连接中",
                fg=ACCENT,
                bg="#332712",
            )

        ips = " / ".join(state.get("ips", [state.get("ip", "")]))
        apk = state.get("apk_update", {}) or {}
        apk_ver = apk.get("version_name", "1.0")
        self._conn_info_label.configure(
            text=(
                f"服务器: {state.get('name')}  |  局域网IP: {ips}  |  "
                f"UDP:{state.get('udp_port')}  画面:{state.get('tcp_port')}  "
                f"音频:{state.get('audio_port')}  升级:{state.get('update_port', 19823)}  |  APK: v{apk_ver}"
            )
        )

        # Keep monitor dropdown synced
        self._populate_monitors(state.get("monitors", []), int(state.get("monitor_index", 1)))

        # Mode sync if changed remotely by Android client
        remote_mode = state.get("mode", "mirror")
        if self._mode_var.get() != remote_mode:
            self._mode_var.set(remote_mode)

        mon_count = int(state.get("monitor_count", 1))
        if mon_count >= 2:
            self._extend_hint.configure(
                text=f"✓ 检测到 {mon_count} 块显示器！选择「副屏扩展模式」后，安卓端将实时显示第 2 块屏幕，可直接把窗口拖过去。",
                fg=GREEN,
            )
        else:
            self._extend_hint.configure(
                text=(
                    "提示：当前仅检测到 1 块显示器，默认自动镜像主屏画面和声音。"
                    "如需把安卓端当作真正的「扩展副屏」，请安装开源虚拟显示器驱动（如 Virtual Display Driver / IddSampleDriver）"
                    "并在 Windows 显示设置中选择「扩展这些显示器」，然后点击「重新检测显示器」。"
                ),
                fg=ACCENT,
            )

        audio_err = state.get("audio_error", "")
        if not state.get("audio_enabled"):
            self._audio_status_label.configure(text="已静音", fg=TEXT_MUTED)
        elif audio_err:
            self._audio_status_label.configure(text=f"⚠ {audio_err}", fg=ACCENT)
        elif state.get("audio_active"):
            self._audio_status_label.configure(text=f"♪ {state.get('audio_device', '')}", fg=GREEN)
        else:
            self._audio_status_label.configure(text="等待设备连接后自动捕获", fg=TEXT_MUTED)

        clients = state.get("clients", [])
        if clients:
            lines = []
            for c in clients:
                mb = c["bytes_sent"] / (1024.0 * 1024.0)
                lines.append(f"• {c['name']} ({c['ip']}) — 已发送 {c['frames_sent']} 帧 / {mb:.1f} MB")
            self._devices_label.configure(text="\n".join(lines), fg=TEXT_PRIMARY)
        else:
            self._devices_label.configure(
                text="暂无设备连接 — 打开同一局域网下的「骆驼投屏」安卓应用即可自动连接并开始投屏。",
                fg=TEXT_MUTED,
            )

    def _apply_settings(self) -> None:
        mode = self._mode_var.get()
        mon_idx = self._monitor_map.get(self._monitor_var.get())
        self.server.update_settings(
            mode=mode,
            monitor_index=mon_idx,
            fps=int(self._fps_var.get()),
            max_width=self._res_value(self._res_var.get()),
            jpeg_quality=int(self._quality_var.get()),
            audio_enabled=bool(self._audio_var.get()),
        )

    def _on_refresh_monitors(self) -> None:
        mons = self.server.refresh_monitors()
        self._append_log(f"已重新检测显示器，共发现 {len(mons)} 块屏幕。")

    def _on_firewall(self) -> None:
        ok, msg = add_firewall_rules()
        self._append_log(msg)
        if ok:
            messagebox.showinfo("骆驼投屏", msg)
        else:
            messagebox.showwarning("骆驼投屏", msg)

    def _on_close(self) -> None:
        self.server.stop()
        self.root.destroy()


def run_headless() -> None:
    def _log(msg: str) -> None:
        print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

    server = CamelCastServer(on_log=_log)
    server.start()
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        server.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="骆驼投屏 电脑服务器端")
    parser.add_argument("--headless", action="store_true", help="无界面后台模式运行")
    args = parser.parse_args()

    if args.headless:
        run_headless()
        return

    root = tk.Tk()
    CamelCastApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
