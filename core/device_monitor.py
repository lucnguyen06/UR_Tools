import logging
import threading
from core.events import WorkerThread, signal
from core.adb_fastboot import ADBFastbootManager


class DeviceMonitor(WorkerThread):
    """Giám sát thiết bị ngầm mỗi giây, chỉ phát signal khi có thay đổi.
    Hỗ trợ pause/resume để tránh poll thiết bị khi đang flash."""
    devices_signal = signal(list)

    # Chu kỳ poll (ms) — 1s để phát hiện thiết bị gần realtime
    POLL_INTERVAL = 1000

    def __init__(self, manager: ADBFastbootManager):
        super().__init__()
        self.manager = manager
        self._stop_event = threading.Event()
        self._paused = False
        self._last = None

    def start(self):
        with self._state_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
        super().start()

    def stop(self):
        self._stop_event.set()

    def pause(self):
        """Tạm dừng giám sát (dùng khi đang flash)."""
        self._paused = True

    def resume(self):
        """Tiếp tục giám sát sau khi flash xong."""
        self._paused = False
        self._last = None  # Force re-scan ngay lần tiếp

    def run(self):
        interval_sec = self.POLL_INTERVAL / 1000.0
        while not self._stop_event.is_set():
            if not self._paused:
                try:
                    devs = self.manager.get_devices() if self.manager.is_available() else []
                except Exception:
                    devs = []
                if self._stop_event.is_set():
                    break
                if devs != self._last:
                    self._last = devs
                    self.devices_signal.emit(devs)
            self._stop_event.wait(interval_sec)
