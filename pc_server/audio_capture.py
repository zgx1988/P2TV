"""Windows system audio loopback capture via PyAudioWPatch (WASAPI)."""

from __future__ import annotations

import threading
import time
from typing import Callable, Optional

from protocol import (
    AUDIO_CHUNK_FRAMES,
    DEFAULT_AUDIO_CHANNELS,
    DEFAULT_AUDIO_SAMPLE_RATE,
    pack_audio_frame,
)

try:
    import pyaudiowpatch as pyaudio  # type: ignore

    HAS_PYAUDIO = True
except Exception:
    pyaudio = None
    HAS_PYAUDIO = False


class AudioCapturer:
    """Captures PC playback audio (WASAPI loopback) and emits framed PCM16 packets."""

    def __init__(
        self,
        on_audio: Callable[[bytes], None],
        enabled: bool = True,
        should_capture: Optional[Callable[[], bool]] = None,
    ) -> None:
        self._on_audio = on_audio
        self._should_capture = should_capture or (lambda: True)
        self._lock = threading.Lock()
        self._enabled = enabled
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._device_name = "未检测到音频设备"
        self._sample_rate = DEFAULT_AUDIO_SAMPLE_RATE
        self._channels = DEFAULT_AUDIO_CHANNELS
        self._available = HAS_PYAUDIO
        self._active = False
        self._last_error = ""

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    @property
    def available(self) -> bool:
        with self._lock:
            return self._available

    @property
    def active(self) -> bool:
        with self._lock:
            return self._active

    @property
    def device_name(self) -> str:
        with self._lock:
            return self._device_name

    @property
    def sample_rate(self) -> int:
        with self._lock:
            return self._sample_rate

    @property
    def channels(self) -> int:
        with self._lock:
            return self._channels

    @property
    def last_error(self) -> str:
        with self._lock:
            return self._last_error

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self._enabled = bool(enabled)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="AudioCapturer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _find_loopback_device(self, pa):
        """Find the WASAPI loopback device matching the default output speaker."""
        wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        default_speakers = pa.get_device_info_by_index(wasapi_info["defaultOutputDevice"])
        if not default_speakers.get("isLoopbackDevice", False):
            for loopback in pa.get_loopback_device_info_generator():
                if default_speakers["name"] in loopback["name"]:
                    return loopback
        # Fallback: first available loopback device.
        for loopback in pa.get_loopback_device_info_generator():
            return loopback
        raise RuntimeError("未找到 WASAPI 回环音频设备")

    def _run(self) -> None:
        if not HAS_PYAUDIO:
            with self._lock:
                self._available = False
                self._last_error = "未安装 PyAudioWPatch，音频回环不可用"
            return

        while not self._stop_event.is_set():
            with self._lock:
                enabled = self._enabled
            if not enabled or not self._should_capture():
                with self._lock:
                    self._active = False
                time.sleep(0.1)
                continue

            pa = None
            stream = None
            try:
                pa = pyaudio.PyAudio()
                loopback = self._find_loopback_device(pa)
                sample_rate = int(loopback.get("defaultSampleRate", DEFAULT_AUDIO_SAMPLE_RATE))
                channels = max(1, min(2, int(loopback.get("maxInputChannels", DEFAULT_AUDIO_CHANNELS))))

                with self._lock:
                    self._device_name = str(loopback.get("name", "WASAPI Loopback"))
                    self._sample_rate = sample_rate
                    self._channels = channels
                    self._available = True
                    self._last_error = ""
                    self._active = True

                stream = pa.open(
                    format=pyaudio.paInt16,
                    channels=channels,
                    rate=sample_rate,
                    frames_per_buffer=AUDIO_CHUNK_FRAMES,
                    input=True,
                    input_device_index=int(loopback["index"]),
                )

                while not self._stop_event.is_set():
                    with self._lock:
                        still_enabled = self._enabled
                    if not still_enabled or not self._should_capture():
                        break
                    try:
                        pcm = stream.read(AUDIO_CHUNK_FRAMES, exception_on_overflow=False)
                        if pcm:
                            self._on_audio(pack_audio_frame(sample_rate, channels, pcm))
                    except Exception:
                        break
            except Exception as exc:
                with self._lock:
                    self._active = False
                    self._last_error = str(exc)
                time.sleep(1.5)
            finally:
                with self._lock:
                    self._active = False
                if stream is not None:
                    try:
                        stream.stop_stream()
                        stream.close()
                    except Exception:
                        pass
                if pa is not None:
                    try:
                        pa.terminate()
                    except Exception:
                        pass
