"""High-speed screen capture and JPEG encoding thread."""

from __future__ import annotations

import threading
import time
from typing import Callable, Optional

import cv2
import mss
import numpy as np

from protocol import clamp_dimensions, pack_video_frame, FRAME_JPEG
from virtual_display import MonitorInfo, list_monitors, pick_monitor_for_mode


class ScreenCapturer:
    """Continuously captures the selected monitor and encodes JPEG frames."""

    def __init__(
        self,
        on_frame: Callable[[bytes, int, int], None],
        mode: str = "mirror",
        monitor_index: int = 1,
        fps: int = 30,
        max_width: int = 1280,
        jpeg_quality: int = 75,
        should_capture: Optional[Callable[[], bool]] = None,
    ) -> None:
        self._on_frame = on_frame
        self._should_capture = should_capture or (lambda: True)
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._mode = mode
        self._monitor_index = monitor_index
        self._fps = max(5, min(60, fps))
        self._max_width = max_width
        self._jpeg_quality = max(25, min(95, jpeg_quality))

        self._monitors: list[MonitorInfo] = list_monitors()
        self._active_monitor: MonitorInfo = pick_monitor_for_mode(
            self._monitors, self._mode, self._monitor_index
        )
        self._actual_fps: float = 0.0
        self._output_width: int = self._active_monitor.width
        self._output_height: int = self._active_monitor.height

    @property
    def monitors(self) -> list[MonitorInfo]:
        with self._lock:
            return list(self._monitors)

    @property
    def active_monitor(self) -> MonitorInfo:
        with self._lock:
            return self._active_monitor

    @property
    def mode(self) -> str:
        with self._lock:
            return self._mode

    @property
    def fps(self) -> int:
        with self._lock:
            return self._fps

    @property
    def actual_fps(self) -> float:
        with self._lock:
            return self._actual_fps

    @property
    def output_size(self) -> tuple[int, int]:
        with self._lock:
            return self._output_width, self._output_height

    @property
    def max_width(self) -> int:
        with self._lock:
            return self._max_width

    @property
    def jpeg_quality(self) -> int:
        with self._lock:
            return self._jpeg_quality

    def refresh_monitors(self) -> list[MonitorInfo]:
        """Re-scan active displays and update the target monitor."""
        mons = list_monitors()
        with self._lock:
            self._monitors = mons
            self._active_monitor = pick_monitor_for_mode(
                mons, self._mode, self._monitor_index
            )
            return list(mons)

    def configure(
        self,
        *,
        mode: Optional[str] = None,
        monitor_index: Optional[int] = None,
        fps: Optional[int] = None,
        max_width: Optional[int] = None,
        jpeg_quality: Optional[int] = None,
    ) -> None:
        with self._lock:
            if mode is not None:
                self._mode = mode
            if monitor_index is not None:
                self._monitor_index = monitor_index
            if fps is not None:
                self._fps = max(5, min(60, int(fps)))
            if max_width is not None:
                self._max_width = int(max_width)
            if jpeg_quality is not None:
                self._jpeg_quality = max(25, min(95, int(jpeg_quality)))
            self._active_monitor = pick_monitor_for_mode(
                self._monitors, self._mode, self._monitor_index
            )

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="ScreenCapturer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _run(self) -> None:
        fps_counter = 0
        fps_window_start = time.monotonic()

        with mss.MSS() as sct:
            while not self._stop_event.is_set():
                if not self._should_capture():
                    with self._lock:
                        self._actual_fps = 0.0
                    time.sleep(0.05)
                    fps_counter = 0
                    fps_window_start = time.monotonic()
                    continue

                loop_start = time.monotonic()
                with self._lock:
                    mon = self._active_monitor
                    fps = self._fps
                    max_width = self._max_width
                    quality = self._jpeg_quality

                region = {
                    "left": mon.left,
                    "top": mon.top,
                    "width": mon.width,
                    "height": mon.height,
                }

                try:
                    raw = sct.grab(region)
                    # raw is BGRA; drop alpha channel directly via numpy view.
                    frame = np.asarray(raw, dtype=np.uint8)[:, :, :3]
                    h, w = frame.shape[:2]
                    out_w, out_h = clamp_dimensions(w, h, max_width)
                    if out_w != w or out_h != h:
                        frame = cv2.resize(frame, (out_w, out_h), interpolation=cv2.INTER_AREA)

                    ok, encoded = cv2.imencode(
                        ".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality]
                    )
                    if ok:
                        packet = pack_video_frame(FRAME_JPEG, encoded.tobytes(), out_w, out_h)
                        with self._lock:
                            self._output_width = out_w
                            self._output_height = out_h
                        self._on_frame(packet, out_w, out_h)
                        fps_counter += 1
                except Exception:
                    # Monitor topology may have changed (e.g., virtual display toggled).
                    self.refresh_monitors()
                    time.sleep(0.1)
                    continue

                now = time.monotonic()
                elapsed_window = now - fps_window_start
                if elapsed_window >= 1.0:
                    with self._lock:
                        self._actual_fps = fps_counter / elapsed_window
                    fps_counter = 0
                    fps_window_start = now

                target_interval = 1.0 / float(fps)
                spent = time.monotonic() - loop_start
                remaining = target_interval - spent
                if remaining > 0.001:
                    time.sleep(remaining)
