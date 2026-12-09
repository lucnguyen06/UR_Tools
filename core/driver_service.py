"""Pure-Python Google USB Driver installer and checker for Windows."""
from __future__ import annotations

import os
import subprocess
import urllib.request
import zipfile

from core.adb_fastboot import get_startup_info
from core.events import WorkerThread, signal
from core.translator import tr

DRIVER_INF_URL = "https://dl.google.com/android/repository/usb_driver_r13-windows.zip"


class DriverInstallWorker(WorkerThread):
    """Thread tải và cài đặt Google USB Driver qua pnputil (yêu cầu Admin)."""

    log_signal = signal(str)
    progress_signal = signal(int)
    finished_signal = signal(bool, str)

    def __init__(self, app_dir: str) -> None:
        super().__init__()
        self.app_dir = app_dir

    def run(self) -> None:
        zip_path = os.path.join(self.app_dir, "usb_driver.zip")
        try:
            self.log_signal.emit(tr("Downloading Google USB Driver..."))
            self.progress_signal.emit(10)

            req = urllib.request.Request(DRIVER_INF_URL, headers={"User-Agent": "URTools/2.0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                total = int(resp.headers.get("Content-Length", 0) or 0)
                downloaded = 0
                with open(zip_path, "wb") as f:
                    while True:
                        chunk = resp.read(8192)
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            pct = int(10 + (downloaded / total) * 40)
                            self.progress_signal.emit(min(pct, 50))

            self.log_signal.emit(tr("✔ Download complete."))
            self.progress_signal.emit(50)

            self.log_signal.emit(tr("Extracting..."))
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(self.app_dir)
            self.progress_signal.emit(70)

            inf_path = None
            extracted_dir = os.path.join(self.app_dir, "usb_driver")
            if os.path.isdir(extracted_dir):
                for f in os.listdir(extracted_dir):
                    if f.lower().endswith(".inf"):
                        inf_path = os.path.join(extracted_dir, f)
                        break

            if not inf_path:
                self.finished_signal.emit(False, tr("No .inf file found in the downloaded driver."))
                return

            self.log_signal.emit(tr("Driver found: {0}").format(os.path.basename(inf_path)))
            self.progress_signal.emit(80)

            self.log_signal.emit(tr("Installing driver (Admin privileges required)..."))
            result = subprocess.run(
                [
                    "powershell",
                    "-Command",
                    f"Start-Process pnputil -ArgumentList '/add-driver \"{inf_path}\" /install' -Verb RunAs -Wait -PassThru",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                startupinfo=get_startup_info(),
                timeout=120,
            )

            self.progress_signal.emit(100)
            if result.returncode == 0:
                self.log_signal.emit(tr("✔ Driver installed successfully!"))
                self.finished_signal.emit(True, tr("Google USB Driver installed successfully."))
            else:
                err = result.stderr.strip() or result.stdout.strip() or tr("Unknown error")
                self.log_signal.emit(err)
                self.finished_signal.emit(False, tr("Installation might have failed: {0}").format(err))
        except Exception as exc:
            self.log_signal.emit("✖ " + tr("Error: {0}").format(exc))
            self.finished_signal.emit(False, str(exc))
        finally:
            try:
                if os.path.exists(zip_path):
                    os.remove(zip_path)
            except Exception:
                pass


class DriverCheckWorker(WorkerThread):
    """Thread kiểm tra driver Android đã cài đặt trên Windows."""

    result_signal = signal(str)

    def run(self) -> None:
        try:
            result = subprocess.run(
                ["pnputil", "/enum-drivers"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                startupinfo=get_startup_info(),
                timeout=15,
            )
            output = result.stdout or ""
            drivers: list[str] = []
            current_block: list[str] = []

            def flush_block() -> None:
                if not current_block:
                    return
                block_text = "\n".join(current_block)
                lower = block_text.lower()
                if any(kw in lower for kw in ("android", "google", "adb", "bootloader", "composite")):
                    drivers.append(block_text)

            for line in output.splitlines():
                if line.strip() == "":
                    flush_block()
                    current_block = []
                else:
                    current_block.append(line)
            flush_block()

            if drivers:
                self.result_signal.emit(
                    tr("Found {0} Android drivers:").format(len(drivers))
                    + "\n\n"
                    + "\n\n".join(drivers)
                )
            else:
                self.result_signal.emit(
                    tr("No Android USB drivers found. You may need to install them.")
                )
        except Exception as exc:
            self.result_signal.emit(tr("Check error: {0}").format(exc))
