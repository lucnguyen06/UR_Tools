"""Pure-Python Scrcpy binary detection, arg construction, and process worker."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading

from core.adb_fastboot import ADBFastbootManager, get_startup_info
from core.events import WorkerThread, signal
from core.translator import tr

SCRCPY_RELEASES_URL = "https://github.com/Genymobile/scrcpy/releases"


def detect_scrcpy(app_dir: str) -> str | None:
    """Tìm scrcpy.exe theo thứ tự: thư mục scrcpy/ trong app → PATH hệ thống."""
    exe_name = "scrcpy.exe" if sys.platform == "win32" else "scrcpy"
    local = os.path.join(app_dir, "scrcpy", exe_name)
    if os.path.isfile(local):
        return local
    return shutil.which("scrcpy")


def build_scrcpy_args(
    manager: ADBFastbootManager,
    max_size: str = "default",
    bitrate: int = 8,
    stay_awake: bool = False,
    borderless: bool = False,
    always_top: bool = False,
    serial: str | None = None,
) -> list[str]:
    """Tạo danh sách arguments cho scrcpy."""
    args: list[str] = []
    if serial:
        args += ["-s", serial]
    else:
        devices = manager.get_devices()
        adb_devices = [d for d in devices if d.get("mode") == "ADB"]
        if adb_devices:
            args += ["-s", adb_devices[0]["serial"]]

    if max_size and str(max_size).lower() != "default":
        args += ["--max-size", str(max_size)]

    args += ["--video-bit-rate", f"{int(bitrate)}M"]

    if stay_awake:
        args.append("--stay-awake")
    if borderless:
        args.append("--window-borderless")
    if always_top:
        args.append("--always-on-top")

    return args


class ScrcpyProcess(WorkerThread):
    """Thread quản lý process scrcpy."""

    output_signal = signal(str)
    finished_signal = signal(int)

    def __init__(self, scrcpy_path: str, args: list[str]) -> None:
        super().__init__()
        self.scrcpy_path = scrcpy_path
        self.args = args
        self._proc: subprocess.Popen[str] | None = None
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.terminate()
            except Exception:
                pass

    def run(self) -> None:
        try:
            cmd = [self.scrcpy_path] + self.args
            self.output_signal.emit(f"Run: scrcpy {' '.join(self.args)}")

            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="ignore",
                startupinfo=get_startup_info(),
                bufsize=1,
            )

            def read_stream(stream) -> None:
                try:
                    for line in iter(stream.readline, ""):
                        if self._cancelled:
                            break
                        stripped = line.rstrip()
                        if stripped:
                            self.output_signal.emit(stripped)
                except Exception:
                    pass

            t1 = threading.Thread(target=read_stream, args=(self._proc.stdout,), daemon=True)
            t2 = threading.Thread(target=read_stream, args=(self._proc.stderr,), daemon=True)
            t1.start()
            t2.start()

            self._proc.wait()
            t1.join(timeout=3)
            t2.join(timeout=3)

            self.finished_signal.emit(self._proc.returncode if self._proc.returncode is not None else -1)
        except Exception as exc:
            self.output_signal.emit("✖ " + tr("Error: {0}").format(exc))
            self.finished_signal.emit(-1)
