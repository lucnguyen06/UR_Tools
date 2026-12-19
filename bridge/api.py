"""PyWebView JS-API coordinator bridging pure-Python core/ workers to the React UI."""
from __future__ import annotations

import json
import logging
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import datetime
from typing import Any

import webview
from webview.dom import DOMEventHandler

from core.adb_fastboot import ADBFastbootManager, load_config, save_config
from core.archive import ARCHIVE_EXTENSIONS, ArchiveExtractWorker, has_7z_support, is_archive, safe_filename
from core.device_monitor import DeviceMonitor
from core.downloader import PlatformToolsDownloader
from core.driver_service import DriverCheckWorker, DriverInstallWorker
from core.events import WorkerThread, signal
from core.flash_worker import FlashWorker
from core.gdrive import (
    GDriveClient,
    GDriveDownloadWorker,
    GDriveSearchWorker,
    human_size,
    split_query_and_os_filters,
)
from core.log_store import (
    RunLogSession,
    clear_run_logs,
    delete_run_log,
    list_run_logs,
    logs_dir,
    read_run_log,
)
from core.otp_service import generate_session_code, init_flash_session, verify_otp
from core.rom_planner import (
    OTP_FLASH_VERIFICATION,
    FlashOptions,
    RomPackage,
    build_flash_plan,
    check_mode_requirement,
    codename_matches,
    detect_lk_partitions,
    filter_flash_images,
    load_rom_folder,
    parse_lock_state,
    parse_rom_config,
)
from core.scrcpy_service import SCRCPY_RELEASES_URL, ScrcpyProcess, build_scrcpy_args, detect_scrcpy
from core.terminal_runner import CommandRunner, build_drop_command, inspect_dropped_file, resolve_command
from core.translator import LANGUAGES, TRANSLATIONS, get_language, language_notifier, set_language, tr

ROM_FOLDER_ID = "1hxTHOs5ua7Q5uWs236hGW_6X7jxaifKq"
THEME_KEYS = ("Dark", "Light", "System")


def _os_arch_label() -> str:
    sys_name = platform.system() or "Windows"
    if sys_name == "Darwin":
        sys_name = "macOS"
    arch = platform.machine() or ""
    if arch.lower() in ("amd64", "x86_64"):
        arch = "x86_64"
    return f"{sys_name} · {arch}" if arch else sys_name


def _app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _default_rom_dest() -> str:
    downloads = os.path.join(os.path.expanduser("~"), "Downloads")
    return os.path.join(downloads, "URTools", "ROMs")


def _sweep_partials(folder: str, rom_name: str) -> None:
    if not rom_name or not os.path.isdir(folder):
        return
    base = safe_filename(rom_name)
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for entry in names:
        if entry.startswith(base + ".") and entry.endswith(".part"):
            try:
                os.remove(os.path.join(folder, entry))
            except OSError:
                pass


class DeviceInfoWorker(WorkerThread):
    """Background worker fetching adb getprop / fastboot getvar device info."""

    info_signal = signal(dict, dict)

    def __init__(self, manager: ADBFastbootManager, device: dict[str, Any]) -> None:
        super().__init__()
        self.manager = manager
        self.device = device

    def run(self) -> None:
        try:
            info = self.manager.get_device_info(self.device["serial"], self.device["mode"])
            self.info_signal.emit(self.device, info)
        except Exception:
            self.info_signal.emit(
                self.device,
                {
                    "serial": self.device["serial"],
                    "mode": self.device["mode"],
                    "name": "N/A",
                    "codename": "N/A",
                    "bootloader": "N/A",
                    "slot": "N/A",
                },
            )


class DeviceCodenameWorker(WorkerThread):
    """Read connected device codename for ROM Library search."""

    done_signal = signal(str, str)
    error_signal = signal(str)

    def __init__(self, manager: ADBFastbootManager) -> None:
        super().__init__()
        self.manager = manager

    def run(self) -> None:
        try:
            if not self.manager.is_available():
                self.error_signal.emit(tr("ADB/Fastboot not configured. Go to Settings to setup."))
                return
            devices = self.manager.get_devices()
            if not devices:
                self.error_signal.emit(tr("No device connected."))
                return
            device = next((d for d in devices if d.get("mode") == "ADB"), devices[0])
            info = self.manager.get_device_info(device["serial"], device["mode"])
            codename = (info.get("codename") or "").strip()
            if not codename or codename.upper() == "N/A":
                self.error_signal.emit(tr("Could not read the device codename."))
                return
            self.done_signal.emit(codename, (info.get("name") or "").strip())
        except Exception as exc:
            self.error_signal.emit(str(exc))


class RebootWaiter(WorkerThread):
    """Wait up to 30s for device to appear in FASTBOOT mode."""

    done_signal = signal(bool, str)
    log_signal = signal(str)

    def __init__(self, manager: ADBFastbootManager, serial: str, timeout: int = 30) -> None:
        super().__init__()
        self.manager = manager
        self.serial = serial
        self.timeout = timeout
        self._cancelled = False
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancelled = True
        self._cancel_event.set()

    def run(self) -> None:
        self.log_signal.emit(tr("Waiting for device to enter FASTBOOT..."))
        start = time.time()
        while not self._cancelled and (time.time() - start < self.timeout):
            try:
                devs = self.manager.get_devices()
            except Exception:
                devs = []
            for d in devs:
                if d.get("mode") == "FASTBOOT":
                    self.log_signal.emit(tr("Device entered FASTBOOT: {0}").format(d["serial"]))
                    self.done_signal.emit(True, d["serial"])
                    return
            self._cancel_event.wait(2.0)
        if not self._cancelled:
            self.done_signal.emit(False, tr("Timeout: Device did not enter FASTBOOT in 30 seconds."))


class AppApi:
    """Exposed PyWebView js_api coordinating backend services and UI events."""

    INFO_REFRESH_INTERVAL = 4.0

    def __init__(self) -> None:
        self._app_dir = _app_dir()
        self.manager = ADBFastbootManager()
        self.monitor = DeviceMonitor(self.manager)
        self.monitor.devices_signal.connect(self._on_devices)

        self._window: webview.Window | None = None
        self._loaded = False
        self._closing = False
        self._cleaned_up = False
        self._force_closing = False
        self._emit_lock = threading.Lock()
        self._buf_lock = threading.Lock()
        self._cleanup_lock = threading.Lock()
        self._info_lock = threading.Lock()

        # Device state
        self._devices: list[dict[str, Any]] = []
        self._active_serial: str | None = None
        self._device_info: dict[str, Any] | None = None
        self._last_ui_key: tuple[str, str, str] | None = None
        self._info_refresh_ts = 0.0
        self._device_product = ""
        self._info_worker: DeviceInfoWorker | None = None

        # ROM & Flash state
        self._rom_pkg: RomPackage | None = None
        self._extract_worker: ArchiveExtractWorker | None = None
        self._reboot_waiter: RebootWaiter | None = None
        self._flash_worker: FlashWorker | None = None
        self._flash_state = "idle"
        self._flash_progress = 0
        self._flash_steps: list[dict[str, Any]] = []
        self._flash_start_ts = 0.0

        # Batched logs & per-run persistent log file
        self._logs_dir = logs_dir(self._app_dir)
        self._run_log: RunLogSession | None = None
        self._flash_log_buf: list[str] = []
        self._terminal_log_buf: list[str] = []
        self._flush_timer: threading.Timer | None = None

        # ROM Library state
        self._romlib_gen = 0
        self._romlib_busy = False
        self._romlib_entries: list[dict[str, Any]] = []
        self._romlib_pending_config = ""
        self._romlib_output_folder = ""
        self._romlib_pending_search = False
        self._romlib_detected_codename = ""
        self._romlib_codename_worker: DeviceCodenameWorker | None = None
        self._romlib_search_worker: GDriveSearchWorker | None = None
        self._romlib_download_worker: GDriveDownloadWorker | None = None
        self._romlib_extract_worker: ArchiveExtractWorker | None = None
        self._retired_workers: set[WorkerThread] = set()

        # Terminal, Scrcpy, Driver, Settings
        self._terminal_runner: CommandRunner | None = None
        self._scrcpy_path = detect_scrcpy(self._app_dir)
        self._scrcpy_proc: ScrcpyProcess | None = None
        self._driver_installer: DriverInstallWorker | None = None
        self._driver_checker: DriverCheckWorker | None = None
        self._pt_downloader: PlatformToolsDownloader | None = None

        language_notifier.language_changed.connect(self._on_language_changed)

    def attach_window(self, window: webview.Window) -> None:
        self._window = window
        window.events.loaded += self._on_window_loaded
        window.events.closing += self._on_window_closing
        window.events.closed += self._on_window_closed

    def _on_window_loaded(self) -> None:
        self._loaded = True
        self._bind_drag_and_drop()
        if not self.monitor.isRunning():
            self.monitor.start()

    def _bind_drag_and_drop(self) -> None:
        if not self._window:
            return
        try:
            doc = self._window.dom.document
            doc.events.dragover += DOMEventHandler(lambda _e: None, prevent_default=True)
            doc.events.drop += DOMEventHandler(self._on_dom_drop, prevent_default=True)
        except Exception:
            logging.exception("Could not attach PyWebView DOM drop handler")

    def _on_dom_drop(self, event: dict[str, Any]) -> None:
        files = ((event or {}).get("dataTransfer") or {}).get("files") or []
        paths: list[str] = []
        for item in files:
            p = item.get("pywebviewFullPath") or item.get("path")
            if p:
                paths.append(os.path.normpath(p))
        if paths:
            self._emit("app:file_dropped", {"paths": paths})

    def _prepare_close(self) -> None:
        self._closing = True
        self._loaded = False
        self._romlib_gen += 1
        with self._buf_lock:
            if self._flush_timer is not None:
                self._flush_timer.cancel()
                self._flush_timer = None
            self._flash_log_buf.clear()
            self._terminal_log_buf.clear()
        self.monitor.stop()

    def _on_window_closing(self) -> bool:
        if self.is_flashing() and not self._force_closing:
            self._emit_async("app:confirm_close", {})
            return False
        self._prepare_close()
        return True

    def _on_window_closed(self) -> None:
        self.cleanup()

    def force_close_app(self) -> dict[str, Any]:
        self._force_closing = True
        self._prepare_close()
        if self._window:
            try:
                self._window.destroy()
            except Exception:
                pass
        else:
            self.cleanup()
        return {"ok": True}

    def is_flashing(self) -> bool:
        return bool(self._flash_worker and self._flash_worker.isRunning())

    def _emit(self, event: str, payload: Any) -> None:
        if self._closing or not self._window or not self._loaded:
            return
        try:
            js = (
                "window.__ntflash_emit && window.__ntflash_emit("
                f"{json.dumps(event)}, {json.dumps(payload, ensure_ascii=False)});"
            )
            with self._emit_lock:
                if self._closing or not self._window or not self._loaded:
                    return
                if hasattr(self._window, "run_js"):
                    self._window.run_js(js)
                else:
                    self._window.evaluate_js(js)
        except Exception:
            pass

    def _emit_async(self, event: str, payload: Any) -> None:
        if self._closing or not self._window or not self._loaded:
            return
        threading.Thread(
            target=self._emit,
            args=(event, payload),
            name="ntflash-emit",
            daemon=True,
        ).start()

    def _queue_log(self, channel: str, text: str) -> None:
        if channel == "flash" and self._run_log is not None:
            self._run_log.write(text)
        if self._closing:
            return
        with self._buf_lock:
            if self._closing:
                return
            if channel == "flash":
                self._flash_log_buf.append(text)
            else:
                self._terminal_log_buf.append(text)
            if self._flush_timer is None:
                self._flush_timer = threading.Timer(0.06, self._flush_logs)
                self._flush_timer.daemon = True
                self._flush_timer.start()

    def _flush_logs(self) -> None:
        if self._closing:
            return
        with self._buf_lock:
            self._flush_timer = None
            if self._closing:
                self._flash_log_buf.clear()
                self._terminal_log_buf.clear()
                return
            flash_lines = self._flash_log_buf[:]
            self._flash_log_buf.clear()
            term_lines = self._terminal_log_buf[:]
            self._terminal_log_buf.clear()
        if flash_lines:
            self._emit("flash:log", {"lines": flash_lines})
        if term_lines:
            self._emit("terminal:output", {"lines": term_lines})

    # ══════════════════════════════════════════════════════════
    #  INITIAL STATE, THEME & I18N
    # ══════════════════════════════════════════════════════════
    def get_initial_state(self) -> dict[str, Any]:
        self._loaded = True
        if not self._closing and not self.monitor.isRunning():
            self.monitor.start()

        cfg = load_config()
        theme = cfg.get("theme", "Dark")
        if theme not in THEME_KEYS:
            theme = "Dark"

        tools = self._tools_status()
        has_7z = has_7z_support()

        return {
            "platform": sys.platform,
            "os_label": _os_arch_label(),
            "language": get_language(),
            "languages": list(LANGUAGES),
            "translations": TRANSLATIONS,
            "theme": theme,
            "tools": tools,
            "devices": list(self._devices),
            "active_serial": self._active_serial,
            "device_info": self._device_info,
            "rom": self._rom_pkg.to_dict() if self._rom_pkg else None,
            "flash": {
                "state": self._flash_state,
                "progress": self._flash_progress,
                "steps": self._flash_steps,
                "elapsed_sec": int(time.monotonic() - self._flash_start_ts) if self.is_flashing() else 0,
            },
            "romlib": {
                "dest": cfg.get("gdrive_dest") or _default_rom_dest(),
                "has_7z": has_7z,
                "busy": self._romlib_busy,
                "entries": self._format_romlib_entries(self._romlib_entries),
                "output_folder": self._romlib_output_folder,
                "pending_config": self._romlib_pending_config,
            },
            "scrcpy": {
                "path": self._scrcpy_path or "",
                "running": bool(self._scrcpy_proc and self._scrcpy_proc.isRunning()),
            },
        }

    def sync_ui_ready(self) -> dict[str, Any]:
        self._loaded = True
        if not self._closing and not self.monitor.isRunning():
            self.monitor.start()
        return {
            "devices": list(self._devices),
            "active_serial": self._active_serial,
            "device_info": self._device_info,
        }

    def _tools_status(self) -> dict[str, Any]:
        self.manager.detect_paths()
        cfg = load_config()
        available = self.manager.is_available()
        adb_ver, fb_ver = self.manager.get_version() if available else ("N/A", "N/A")
        return {
            "available": available,
            "adb_version": adb_ver,
            "fastboot_version": fb_ver,
            "platform_tools_path": cfg.get("platform_tools_path", "") or "",
        }

    def set_theme(self, theme: str) -> dict[str, Any]:
        if theme not in THEME_KEYS:
            theme = "Dark"
        cfg = load_config()
        cfg["theme"] = theme
        save_config(cfg)
        return {"ok": True, "theme": theme}

    def sync_resolved_theme(self, is_dark: bool) -> dict[str, Any]:
        if sys.platform == "win32":
            try:
                import ctypes

                hwnd = ctypes.windll.user32.FindWindowW(None, "UR Tools")
                if hwnd:
                    val = ctypes.c_int(1 if is_dark else 0)
                    # Attribute 20 works on Windows 10 20H1+/11; 19 is for Windows 10 1809–1909.
                    res = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, 20, ctypes.byref(val), ctypes.sizeof(val)
                    )
                    if res != 0:
                        ctypes.windll.dwmapi.DwmSetWindowAttribute(
                            hwnd, 19, ctypes.byref(val), ctypes.sizeof(val)
                        )
            except Exception:
                pass
        return {"ok": True}

    def set_language(self, lang: str) -> dict[str, Any]:
        changed = set_language(lang)
        return {"ok": True, "changed": changed, "language": get_language()}

    def _on_language_changed(self, lang: str) -> None:
        self._emit("app:language", {"language": lang})

    def open_external_url(self, url: str) -> dict[str, Any]:
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            webbrowser.open(url)
            return {"ok": True}
        return {"ok": False}

    def open_folder(self, path: str) -> dict[str, Any]:
        if path and os.path.isdir(path):
            if sys.platform == "win32":
                os.startfile(path)  # noqa: S606
            else:
                webbrowser.open(f"file://{os.path.abspath(path)}")
            return {"ok": True}
        return {"ok": False}

    def _resolve_cmd_dir(self) -> str:
        self.manager.detect_paths()
        for tool_path in (self.manager.adb_path, self.manager.fastboot_path):
            if tool_path:
                parent = os.path.dirname(os.path.abspath(tool_path))
                if os.path.isdir(parent):
                    return parent
        local_pt = os.path.join(self._app_dir, "platform-tools")
        if os.path.isdir(local_pt):
            return local_pt
        if os.path.isdir(self._app_dir):
            return self._app_dir
        return os.getcwd()

    def open_cmd(self) -> dict[str, Any]:
        target_dir = self._resolve_cmd_dir()
        env = os.environ.copy()
        adb_name = "adb.exe" if sys.platform == "win32" else "adb"
        fb_name = "fastboot.exe" if sys.platform == "win32" else "fastboot"
        has_tools_in_dir = (
            os.path.isfile(os.path.join(target_dir, adb_name))
            or os.path.isfile(os.path.join(target_dir, fb_name))
        )
        if has_tools_in_dir or self.manager.is_available():
            cur_path = env.get("PATH", "")
            parts = [p for p in cur_path.split(os.pathsep) if p]
            norm_target = os.path.normcase(os.path.abspath(target_dir))
            if not any(os.path.normcase(os.path.abspath(p)) == norm_target for p in parts):
                env["PATH"] = f"{target_dir}{os.pathsep}{cur_path}" if cur_path else target_dir

        try:
            if sys.platform == "win32":
                subprocess.Popen(
                    ["cmd.exe", "/K"],
                    cwd=target_dir,
                    env=env,
                    creationflags=subprocess.CREATE_NEW_CONSOLE,
                    close_fds=True,
                )
            elif sys.platform == "darwin":
                subprocess.Popen(
                    ["open", "-a", "Terminal", target_dir],
                    env=env,
                    close_fds=True,
                )
            else:
                term = next(
                    (
                        shutil.which(name)
                        for name in (
                            "x-terminal-emulator",
                            "gnome-terminal",
                            "konsole",
                            "xfce4-terminal",
                            "xterm",
                        )
                        if shutil.which(name)
                    ),
                    None,
                )
                if not term:
                    return {"ok": False, "error": tr("No supported terminal emulator found.")}
                subprocess.Popen([term], cwd=target_dir, env=env, close_fds=True)
            return {"ok": True, "cwd": target_dir}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ══════════════════════════════════════════════════════════
    #  DEVICE TELEMETRY & QUICK REBOOT
    # ══════════════════════════════════════════════════════════
    def _on_devices(self, devices: list[dict[str, Any]]) -> None:
        self._devices = devices
        if not devices:
            self._active_serial = None
            self._device_info = None
            with self._info_lock:
                self._last_ui_key = None
                self._info_refresh_ts = 0.0
            self._emit("devices:updated", {"devices": [], "active_serial": None, "device_info": None})
            return

        active = next((d for d in devices if d.get("serial") == self._active_serial), None)
        if active is None:
            active = devices[0]
        self._active_serial = active["serial"]

        self._emit(
            "devices:updated",
            {"devices": devices, "active_serial": self._active_serial, "device_info": self._device_info},
        )
        self._maybe_fetch_device_info(active)

    def _maybe_fetch_device_info(self, device: dict[str, Any], force: bool = False) -> None:
        ui_key = (device["serial"], device["mode"], device["state"])
        with self._info_lock:
            now = time.monotonic()
            stale = (now - self._info_refresh_ts) >= self.INFO_REFRESH_INTERVAL
            if force or ui_key != self._last_ui_key or stale:
                self._last_ui_key = ui_key
                self._info_refresh_ts = now
                worker = DeviceInfoWorker(self.manager, device)
                worker.info_signal.connect(self._on_device_info)
                worker.start()
                self._info_worker = worker

    def _on_device_info(self, device: dict[str, Any], info: dict[str, Any]) -> None:
        if device.get("serial") != self._active_serial:
            return
        self._device_info = info
        codename = info.get("codename", "")
        if codename and codename != "N/A":
            self._device_product = codename
        self._emit("device:info", {"device": device, "info": info})

    def refresh_devices(self) -> dict[str, Any]:
        self.monitor._last = None
        try:
            devs = self.manager.get_devices() if self.manager.is_available() else []
        except Exception:
            devs = []
        self._on_devices(devs)
        if devs:
            active = next((d for d in devs if d["serial"] == self._active_serial), devs[0])
            self._maybe_fetch_device_info(active, force=True)
        return {"ok": True, "devices": devs}

    def select_device(self, serial: str) -> dict[str, Any]:
        match = next((d for d in self._devices if d.get("serial") == serial), None)
        if not match:
            return {"ok": False}
        self._active_serial = serial
        with self._info_lock:
            self._last_ui_key = None
        self._device_info = None
        self._emit(
            "devices:updated",
            {"devices": self._devices, "active_serial": serial, "device_info": None},
        )
        self._maybe_fetch_device_info(match, force=True)
        return {"ok": True}

    def reboot_device(self, target: str) -> dict[str, Any]:
        d = next((x for x in self._devices if x.get("serial") == self._active_serial), None)
        if not d:
            return {"ok": False, "error": tr("No device connected.")}
        args = ["-s", d["serial"], "reboot"] + ([target] if target != "system" else [])
        if d["mode"] == "ADB":
            _, err, rc = self.manager.run_adb(args)
        else:
            _, err, rc = self.manager.run_fastboot(args)
        if rc == 0:
            return {"ok": True, "title": tr("Command sent"), "message": tr("Rebooting to {0}.").format(target)}
        return {"ok": False, "title": tr("Failed"), "message": err or tr("Unknown error")}

    # ══════════════════════════════════════════════════════════
    #  ROM SELECTION, EXTRACTION & PLANNING
    # ══════════════════════════════════════════════════════════
    def pick_rom_file(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False}
        patterns = ";".join(f"*{ext}" for ext in ARCHIVE_EXTENSIONS)
        file_types = (
            f"ROM Files (*.install;{patterns})",
            "Install Files (*.install)",
            f"ROM Archives ({patterns})",
        )
        selected = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=file_types)
        if not selected:
            return {"ok": False, "cancelled": True}
        return self.load_rom_path(selected[0])

    def pick_rom_folder(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False}
        selected = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        if not selected:
            return {"ok": False, "cancelled": True}
        return self.load_rom_path(selected[0])

    def clear_rom(self) -> dict[str, Any]:
        self._rom_pkg = None
        self._emit("rom:loaded", {"rom": None})
        return {"ok": True}

    def load_rom_path(self, path: str) -> dict[str, Any]:
        path = os.path.normpath(path)
        if os.path.isdir(path):
            pkg = load_rom_folder(path)
            self._rom_pkg = pkg
            self._emit("rom:loaded", {"rom": pkg.to_dict()})
            return {"ok": True, "rom": pkg.to_dict()}

        if is_archive(path):
            return self._start_rom_extract(path)

        pkg = parse_rom_config(path)
        if pkg.error and not pkg.images:
            if not self._rom_pkg:
                self._emit("rom:error", {"path": path, "error": pkg.error})
            return {"ok": False, "error": pkg.error}
        self._rom_pkg = pkg
        self._emit("rom:loaded", {"rom": pkg.to_dict()})
        return {"ok": not bool(pkg.error), "rom": pkg.to_dict(), "error": pkg.error}

    def _start_rom_extract(self, archive_path: str) -> dict[str, Any]:
        if self._extract_worker is not None and self._extract_worker.isRunning():
            return {"ok": False, "error": tr("Please wait.")}
        folder = os.path.dirname(os.path.abspath(archive_path))
        self._emit("rom:extract_progress", {"path": archive_path, "progress": 0, "status": tr("Extracting {0}...").format(os.path.basename(archive_path))})
        self._queue_log("flash", tr("Extracting {0}...").format(archive_path))

        worker = ArchiveExtractWorker(archive_path, folder)
        worker.progress_signal.connect(
            lambda v, p=archive_path: self._emit(
                "rom:extract_progress",
                {"path": p, "progress": v, "status": tr("Extracting... {0}%").format(v)},
            )
        )
        worker.status_signal.connect(
            lambda s, p=archive_path: self._emit("rom:extract_progress", {"path": p, "status": s})
        )
        worker.log_signal.connect(lambda line: self._queue_log("flash", line))
        worker.finished_signal.connect(lambda ok, res, p=archive_path: self._on_extract_done(ok, res, p))
        self._extract_worker = worker
        worker.start()
        return {"ok": True, "extracting": True}

    def _on_extract_done(self, ok: bool, result: str, archive_path: str) -> None:
        self._extract_worker = None
        if not ok:
            self._queue_log("flash", f"✖ {result}")
            self._emit("rom:extract_done", {"ok": False, "path": archive_path, "error": result})
            return
        if os.path.isdir(result):
            pkg = load_rom_folder(result)
        else:
            pkg = parse_rom_config(result)
        self._rom_pkg = pkg
        self._emit("rom:extract_done", {"ok": True, "rom": pkg.to_dict()})
        self._emit("rom:loaded", {"rom": pkg.to_dict()})

    def preview_flash_plan(self, options_dict: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self._rom_pkg:
            return {"selected_count": 0, "skipped_partitions": [], "steps": []}
        opts = FlashOptions.from_dict(options_dict)
        selected, skipped = filter_flash_images(self._rom_pkg.images, opts)
        steps, _ = build_flash_plan(self._rom_pkg, opts, approved_lk=None)
        return {
            "selected_count": len(selected),
            "skipped_partitions": [img["partition"] for img in skipped],
            "steps": [{"index": i, "label": s["display_label"]} for i, s in enumerate(steps)],
        }

    # ══════════════════════════════════════════════════════════
    #  FLASH EXECUTION WORKFLOW (PRESERVES ALL SAFETY GATES)
    # ══════════════════════════════════════════════════════════
    def preflight_flash(self, options_dict: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self._rom_pkg or not self._rom_pkg.rom_dir:
            return {"ok": False, "error": tr("No configuration file selected.")}
        if not self._rom_pkg.images:
            return {
                "ok": False,
                "error": tr("No firmware/system files found in ROM directories. Please check the config file."),
            }
        opts = FlashOptions.from_dict(options_dict)
        selected, _ = filter_flash_images(self._rom_pkg.images, opts)
        if not selected:
            return {"ok": False, "error": tr("No flashable images remain after applying flash options.")}
        if not self.manager.is_available():
            return {"ok": False, "error": tr("ADB/Fastboot not configured. Go to Settings to setup.")}

        try:
            fresh_devices = self.manager.get_devices()
        except Exception:
            fresh_devices = []
        self._on_devices(fresh_devices)

        if not fresh_devices:
            return {"ok": False, "error": tr("No device connected.")}

        d = next((x for x in fresh_devices if x["serial"] == self._active_serial), fresh_devices[0])
        self._active_serial = d["serial"]

        info = self._device_info
        if not info or info.get("serial") != d["serial"] or info.get("codename") in ("", "—", "N/A"):
            info = self.manager.get_device_info(d["serial"], d["mode"])
            self._device_info = info
            self._emit("device:info", {"device": d, "info": info})

        serial_val = (info.get("serial") or "").strip()
        codename_val = (info.get("codename") or "").strip()
        if not serial_val or serial_val in ("—", "N/A") or not codename_val or codename_val in ("—", "N/A"):
            return {"ok": False, "error": tr("Missing device serial or codename. Cannot proceed with flash.")}

        device_codename = codename_val.lower()
        rom_codenames = [c.lower() for c in self._rom_pkg.codenames if c]
        brand = (self._rom_pkg.brand or "xiaomi").lower()

        warning_prefix = ""
        if rom_codenames and device_codename not in ("n/a", "unknown"):
            if not any(codename_matches(device_codename, rc) for rc in rom_codenames):
                joined = ", ".join(rom_codenames)
                if brand == "oplus":
                    warning_prefix = tr(
                        "WARNING: Device codename ({0}) does not match ROM ({1}).\nPlease double check before flashing!\n\n"
                    ).format(device_codename, joined)
                else:
                    return {
                        "ok": False,
                        "error": tr("Device info mismatch!\nDevice: {0}\nROM: {1}").format(device_codename, joined),
                    }

        lock_state = parse_lock_state(info.get("bootloader", ""))
        if lock_state is False:
            self._queue_log("flash", "⚠ " + tr("Bootloader is locked") + " — " + tr("Continuing anyway."))

        return {
            "ok": True,
            "device": d,
            "device_info": info,
            "partition_count": len(selected),
            "is_adb": d["mode"] == "ADB",
            "warning_prefix": warning_prefix,
            "wipe_data": opts.wipe_data,
            "otp_required": OTP_FLASH_VERIFICATION,
        }

    def start_flash(
        self,
        options_dict: dict[str, Any] | None = None,
        approved_lk: list[str] | None = None,
    ) -> dict[str, Any]:
        if self.is_flashing():
            return {"ok": False, "error": tr("Please wait.")}
        if not self._rom_pkg:
            return {"ok": False, "error": tr("No configuration file selected.")}

        d = next((x for x in self._devices if x.get("serial") == self._active_serial), None)
        if not d:
            try:
                devs = self.manager.get_devices()
            except Exception:
                devs = []
            if not devs:
                return {"ok": False, "error": tr("No device connected.")}
            d = devs[0]

        opts_dict = options_dict or {}
        if d["mode"] == "ADB":
            self._flash_state = "running"
            self._flash_progress = 0
            self._flash_start_ts = time.monotonic()
            self._begin_run_log(serial=d["serial"], options_dict=opts_dict)
            self._emit("flash:state", {"state": "running", "label": tr("Flashing"), "clear_log": True})
            self._queue_log("flash", tr("Rebooting device to Bootloader..."))

            ok, err = self.manager.reboot_to_bootloader(d["serial"], d["mode"])
            if not ok:
                msg = tr("Cannot reboot to bootloader: {0}").format(err)
                self._queue_log("flash", f"✖ {msg}")
                self._finish_run_log("fail", msg)
                self._flash_state = "error"
                self._emit("flash:finished", {"ok": False, "message": msg, "state": "error"})
                return {"ok": False, "error": msg}

            waiter = RebootWaiter(self.manager, d["serial"])
            waiter.log_signal.connect(lambda line: self._queue_log("flash", line))
            waiter.done_signal.connect(
                lambda success, res, o=opts_dict, lk=approved_lk: self._on_adb_reboot_done(success, res, o, lk)
            )
            self._reboot_waiter = waiter
            waiter.start()
            return {"ok": True, "waiting_bootloader": True}

        return self._execute_fastboot_flash(d["serial"], opts_dict, approved_lk, skip_mode_prompt=False)

    def _begin_run_log(self, serial: str = "", options_dict: dict[str, Any] | None = None) -> None:
        if self._run_log is not None:
            return
        info = self._device_info or {}
        codename = info.get("codename") or self._device_product or ""
        if codename in ("N/A", "—"):
            codename = ""
        device_name = info.get("name") or ""
        if device_name in ("N/A", "—"):
            device_name = ""
        rom_name = (
            os.path.basename(self._rom_pkg.source_path)
            if self._rom_pkg and self._rom_pkg.source_path
            else ""
        )
        brand = self._rom_pkg.brand if self._rom_pkg else ""
        try:
            self._run_log = RunLogSession(
                self._logs_dir,
                codename=codename,
                device_name=device_name,
                serial=serial or (self._active_serial or ""),
                rom_name=rom_name,
                brand=brand,
                options=options_dict or {},
            )
        except OSError:
            logging.exception("Could not open run log file")
            self._run_log = None

    def _finish_run_log(self, status: str, message: str = "") -> None:
        session = self._run_log
        if session is None:
            return
        self._run_log = None
        session.finish(status, message)

    def _on_adb_reboot_done(
        self,
        success: bool,
        serial_or_error: str,
        options_dict: dict[str, Any],
        approved_lk: list[str] | None,
    ) -> None:
        self._reboot_waiter = None
        if not success:
            self._flash_state = "error"
            self._queue_log("flash", f"✖ {serial_or_error}")
            self._finish_run_log("fail", serial_or_error)
            self._emit("flash:finished", {"ok": False, "message": serial_or_error, "state": "error"})
            return
        self._queue_log("flash", "")
        self._execute_fastboot_flash(serial_or_error, options_dict, approved_lk, skip_mode_prompt=False)

    def _verify_unlocked_fastboot(self, serial: str) -> bool:
        _, err, _ = self.manager.run_fastboot(["-s", serial, "getvar", "unlocked"], timeout=8)
        state = None
        for line in (err or "").splitlines():
            if "unlocked:" in line:
                state = line.split(":", 1)[1].strip().lower() in ("yes", "true")
                break
        if state is False:
            if self._device_info:
                self._device_info["bootloader"] = "Locked 🔒"
            self._queue_log("flash", "⚠ " + tr("Bootloader is locked") + " — " + tr("Continuing anyway."))
        elif state is None:
            self._queue_log("flash", "⚠ " + tr("Could not read the bootloader lock state."))
        else:
            if self._device_info:
                self._device_info["bootloader"] = "Unlocked ✔"
            self._queue_log("flash", "🔓 " + tr("Bootloader unlocked. Continuing."))
        if self._device_info:
            d = next((x for x in self._devices if x.get("serial") == serial), {"serial": serial, "mode": "FASTBOOT", "state": "fastboot"})
            self._emit("device:info", {"device": d, "info": self._device_info})
        return True

    def _execute_fastboot_flash(
        self,
        serial: str,
        options_dict: dict[str, Any],
        approved_lk: list[str] | None,
        skip_mode_prompt: bool,
    ) -> dict[str, Any]:
        if not self._rom_pkg:
            return {"ok": False, "error": tr("No configuration file selected.")}
        self._verify_unlocked_fastboot(serial)

        opts = FlashOptions.from_dict(options_dict)
        active_dev = next((x for x in self._devices if x.get("serial") == serial), self._devices[0] if self._devices else {})
        is_userspace = (active_dev.get("state") or "").lower() == "fastbootd"

        if not skip_mode_prompt:
            req_mode = check_mode_requirement(self._rom_pkg.brand, is_userspace, opts)
            if req_mode == "bootloader":
                self._flash_state = "idle"
                self._emit("flash:state", {"state": "idle", "label": tr("Idle")})
                msg = (
                    tr("You checked Fix options. For OPLUS, please boot to Bootloader to perform these fixes safely.")
                    if self._rom_pkg.brand == "oplus"
                    else tr("Device is in FastbootD (Userspace).\n\nFor Xiaomi/others, please boot to Bootloader for safe flashing.")
                )
                self._emit("flash:mode_required", {"serial": serial, "target": "bootloader", "message": msg, "options": options_dict})
                return {"ok": True, "mode_switch_required": "bootloader"}
            if req_mode == "fastbootd":
                self._flash_state = "idle"
                self._emit("flash:state", {"state": "idle", "label": tr("Idle")})
                msg = tr("Device is in Bootloader.\n\nFor OPLUS (without Fixes), please boot to FastbootD (Userspace) for safe flashing.")
                self._emit("flash:mode_required", {"serial": serial, "target": "fastboot", "message": msg, "options": options_dict})
                return {"ok": True, "mode_switch_required": "fastboot"}

        if approved_lk is None and not opts.skip_lk:
            lk_parts = detect_lk_partitions(self._rom_pkg.images, opts)
            if lk_parts:
                self._flash_state = "idle"
                self._emit("flash:state", {"state": "idle", "label": tr("Idle")})
                self._emit(
                    "flash:lk_confirm",
                    {"serial": serial, "partitions": lk_parts, "options": options_dict},
                )
                return {"ok": True, "lk_confirm_required": lk_parts}

        steps, skipped_logs = build_flash_plan(
            self._rom_pkg,
            opts,
            approved_lk=set(approved_lk or []) if approved_lk is not None else None,
        )

        self._flash_steps = [{"index": i, "label": s["display_label"], "status": FlashWorker.PENDING} for i, s in enumerate(steps)]
        self._flash_state = "running"
        self._flash_progress = 0
        self._flash_start_ts = time.monotonic()

        self._begin_run_log(serial=serial, options_dict=options_dict)
        self._emit("flash:steps", {"steps": self._flash_steps})
        self._emit("flash:state", {"state": "running", "label": tr("Flashing")})

        for line in skipped_logs:
            self._queue_log("flash", line)

        info = self._device_info or {}
        name = info.get("name", "N/A")
        codename = info.get("codename", "N/A")
        bootloader = info.get("bootloader", "N/A")
        slot = info.get("slot", "N/A")
        if codename and codename not in ("N/A", "—"):
            self._device_product = codename

        self._queue_log("flash", tr("Device: {0}").format(name))
        self._queue_log("flash", tr("Codename: {0}").format(codename))
        self._queue_log("flash", "🔐 " + tr("Bootloader: {0}").format(bootloader))
        self._queue_log("flash", tr("Slot: {0}").format(slot))
        self._queue_log("flash", "")

        if self.monitor:
            self.monitor.pause()

        worker = FlashWorker(self.manager, steps, serial=serial)
        worker.log_signal.connect(lambda text: self._queue_log("flash", text))
        worker.step_signal.connect(self._on_flash_step)
        worker.progress_signal.connect(self._on_flash_progress)
        worker.sparse_signal.connect(self._on_flash_sparse)
        worker.ask_continue_signal.connect(lambda step_name: self._emit("flash:ask_continue", {"step": step_name}))
        worker.finished_signal.connect(self._on_flash_done)
        self._flash_worker = worker
        worker.start()
        return {"ok": True, "started": True}

    def switch_mode_and_wait(self, serial: str, target: str, options_dict: dict[str, Any]) -> dict[str, Any]:
        mode_name = tr("Bootloader") if target == "bootloader" else "FastbootD"
        self._flash_state = "running"
        self._emit("flash:state", {"state": "running", "label": tr("Flashing")})
        self._queue_log(
            "flash",
            tr("Rebooting device to Bootloader...") if target == "bootloader" else tr("Rebooting to FastbootD..."),
        )
        self.manager.run_fastboot(["-s", serial, "reboot", target])
        waiter = RebootWaiter(self.manager, serial)
        waiter.log_signal.connect(lambda line: self._queue_log("flash", line))
        waiter.done_signal.connect(
            lambda ok, res, m=mode_name, o=options_dict: self._on_mode_switch_done(ok, res, m, o)
        )
        self._reboot_waiter = waiter
        waiter.start()
        return {"ok": True}

    def _on_mode_switch_done(
        self,
        success: bool,
        serial_or_error: str,
        mode_name: str,
        options_dict: dict[str, Any],
    ) -> None:
        self._reboot_waiter = None
        self._flash_state = "idle"
        self._emit("flash:state", {"state": "idle", "label": tr("Idle")})
        if success:
            self._queue_log("flash", tr("Device entered {0} successfully!").format(mode_name))
            self._emit(
                "flash:mode_switched",
                {"ok": True, "serial": serial_or_error, "mode_name": mode_name, "options": options_dict},
            )
        else:
            self._queue_log("flash", f"✖ {serial_or_error}")
            self._finish_run_log("fail", serial_or_error)
            self._emit("flash:mode_switched", {"ok": False, "error": serial_or_error})

    def continue_after_mode_switch(
        self,
        serial: str,
        options_dict: dict[str, Any],
        approved_lk: list[str] | None = None,
    ) -> dict[str, Any]:
        return self._execute_fastboot_flash(serial, options_dict, approved_lk, skip_mode_prompt=True)

    def _on_flash_step(self, idx: int, status: int) -> None:
        if 0 <= idx < len(self._flash_steps):
            self._flash_steps[idx]["status"] = status
        self._emit("flash:step", {"index": idx, "status": status, "total": len(self._flash_steps)})

    def _on_flash_progress(self, value: int) -> None:
        self._flash_progress = value
        self._emit("flash:progress", {"value": value})

    def _on_flash_sparse(self, idx: int, partition: str, current: int, total: int) -> None:
        self._emit(
            "flash:sparse",
            {"index": idx, "partition": partition, "current": current, "total": total},
        )

    def _on_flash_done(self, ok: bool, message: str) -> None:
        self._flush_logs()
        if self.monitor:
            self.monitor.resume()
        if ok:
            self._flash_state = "success"
            self._flash_progress = 100
            for step in self._flash_steps:
                step["status"] = FlashWorker.SUCCESS
            status = "ok"
        else:
            self._flash_state = "error"
            cancelled = bool(getattr(self._flash_worker, "_cancelled", False))
            status = "aborted" if cancelled else "fail"
        self._finish_run_log(status, message)
        self._emit(
            "flash:finished",
            {
                "ok": ok,
                "message": message,
                "state": self._flash_state,
                "total_steps": len(self._flash_steps),
            },
        )

    def cancel_flash(self) -> dict[str, Any]:
        cancelled_waiter = False
        if self._reboot_waiter and self._reboot_waiter.isRunning():
            self._reboot_waiter.cancel()
            cancelled_waiter = True
        if self._flash_worker and self._flash_worker.isRunning():
            self._flash_worker.cancel()
            return {"ok": True}
        if cancelled_waiter:
            self._finish_run_log("aborted", tr("Cancelled."))
            return {"ok": True}
        return {"ok": False}

    def logs_list(self) -> dict[str, Any]:
        os.makedirs(self._logs_dir, exist_ok=True)
        active = self._run_log.filename if self._run_log else ""
        return {
            "ok": True,
            "dir": self._logs_dir,
            "active": active,
            "files": list_run_logs(self._logs_dir, active_filename=active),
        }

    def logs_read(self, filename: str) -> dict[str, Any]:
        ok, data = read_run_log(self._logs_dir, filename)
        return {
            "ok": ok,
            "filename": filename,
            "content": data if ok else "",
            "error": "" if ok else data,
        }

    def logs_delete(self, filename: str) -> dict[str, Any]:
        active = self._run_log.filename if self._run_log else ""
        if active and filename == active:
            return {"ok": False, "error": tr("Cannot delete a log while it is actively being written.")}
        ok, err = delete_run_log(self._logs_dir, filename)
        if not ok:
            return {"ok": False, "error": err}
        return {
            "ok": True,
            "files": list_run_logs(self._logs_dir, active_filename=active),
        }

    def logs_clear_all(self) -> dict[str, Any]:
        active = self._run_log.filename if self._run_log else ""
        deleted = clear_run_logs(self._logs_dir, keep_filename=active)
        return {
            "ok": True,
            "deleted": deleted,
            "files": list_run_logs(self._logs_dir, active_filename=active),
        }

    def logs_open_folder(self) -> dict[str, Any]:
        os.makedirs(self._logs_dir, exist_ok=True)
        return self.open_folder(self._logs_dir)

    def reply_flash_continue(self, yes: bool) -> dict[str, Any]:
        if self._flash_worker:
            self._flash_worker.reply_continue(bool(yes))
            return {"ok": True}
        return {"ok": False}

    def export_flash_log(self, content: str) -> dict[str, Any]:
        if not self._window:
            return {"ok": False}
        text = (content or "").strip()
        if not text:
            return {"ok": False, "error": tr("No log content.")}
        now = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        model = self._device_product or (self._device_info or {}).get("codename", "")
        if not model or model in ("N/A", "—"):
            model = "unknown"
        model = model.replace(" ", "_").replace("/", "-").replace("\\", "-")
        default_name = f"{now}_{model}.txt"

        dest = self._window.create_file_dialog(
            webview.FileDialog.SAVE,
            save_filename=default_name,
            file_types=("Text Files (*.txt)", "All files (*.*)"),
        )
        if not dest:
            return {"ok": False, "cancelled": True}
        out_path = dest[0] if isinstance(dest, (list, tuple)) else dest
        try:
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(text)
            return {"ok": True, "filename": os.path.basename(out_path), "path": out_path}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def otp_init(self, serial: str, codename: str) -> dict[str, Any]:
        session_code = generate_session_code(serial, codename)
        res = init_flash_session(session_code, serial, codename)
        return {"session_code": session_code, **res}

    def otp_verify(self, session_code: str, otp_code: str, serial: str, codename: str) -> dict[str, Any]:
        return verify_otp(session_code, otp_code, serial, codename)

    # ══════════════════════════════════════════════════════════
    #  ROM LIBRARY (GOOGLE DRIVE & LOCAL EXTRACT)
    # ══════════════════════════════════════════════════════════
    @staticmethod
    def _format_romlib_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        formatted = []
        for entry in entries:
            formatted.append({
                "id": entry.get("id", ""),
                "name": entry.get("name", ""),
                "path": entry.get("path", "") or "",
                "os_version": entry.get("os_version", "") or "",
                "size": entry.get("size"),
                "size_text": human_size(entry.get("size")) or "—",
            })
        return formatted

    def _romlib_begin(self) -> int:
        self._romlib_gen += 1
        return self._romlib_gen

    def _romlib_set_busy(self, busy: bool) -> None:
        self._romlib_busy = bool(busy)
        self._emit("romlib:busy", {"busy": self._romlib_busy})

    def romlib_detect_codename(self) -> dict[str, Any]:
        if self._romlib_busy:
            return {"ok": False}
        if not self.manager.is_available():
            return {"ok": False, "error": tr("ADB/Fastboot not configured. Go to Settings to setup.")}
        self._romlib_set_busy(True)
        self._emit("romlib:status", {"text": tr("Reading device codename...")})
        gen = self._romlib_begin()
        worker = DeviceCodenameWorker(self.manager)
        worker.done_signal.connect(lambda code, name, g=gen: self._on_romlib_codename(code, name, g))
        worker.error_signal.connect(lambda msg, g=gen: self._on_romlib_codename_err(msg, g))
        worker.finished.connect(lambda g=gen: self._on_romlib_codename_finished(g))
        self._romlib_codename_worker = worker
        worker.start()
        return {"ok": True}

    def _on_romlib_codename(self, codename: str, name: str, gen: int) -> None:
        if gen != self._romlib_gen:
            return
        self._romlib_pending_search = True
        self._romlib_detected_codename = codename
        self._emit("romlib:codename_detected", {"codename": codename, "name": name})

    def _on_romlib_codename_err(self, message: str, gen: int) -> None:
        if gen != self._romlib_gen:
            return
        self._emit("romlib:error", {"error": message})

    def _on_romlib_codename_finished(self, gen: int) -> None:
        if gen != self._romlib_gen:
            return
        self._romlib_set_busy(False)
        if self._romlib_pending_search:
            self._romlib_pending_search = False
            code = self._romlib_detected_codename
            self._romlib_detected_codename = ""
            if code:
                self.romlib_search(code)

    def romlib_search(self, query: str) -> dict[str, Any]:
        if self._romlib_busy:
            return {"ok": False}
        codenames, os_filters = split_query_and_os_filters(query)
        if not codenames:
            return {"ok": False, "error": tr("Enter a codename or detect the connected device.")}

        self._romlib_entries = []
        self._romlib_pending_config = ""
        self._romlib_output_folder = ""
        self._romlib_set_busy(True)
        query_label = ", ".join(codenames)
        if os_filters:
            query_label = f"{query_label} ({', '.join(os_filters)})"
        msg = tr("Searching for {0}...").format(query_label)
        self._emit("romlib:status", {"text": msg})

        gen = self._romlib_begin()
        worker = GDriveSearchWorker(
            GDriveClient(),
            codenames,
            folder_id=ROM_FOLDER_ID,
            recursive=True,
            os_filters=os_filters,
        )
        worker.done_signal.connect(lambda entries, g=gen: self._on_romlib_search_done(entries, g))
        worker.error_signal.connect(lambda err, g=gen: self._on_romlib_search_err(err, g))
        worker.finished.connect(lambda g=gen: self._on_romlib_worker_finished(g))
        self._romlib_search_worker = worker
        worker.start()
        return {"ok": True}

    def _on_romlib_worker_finished(self, gen: int) -> None:
        if gen == self._romlib_gen:
            self._romlib_set_busy(False)

    def _on_romlib_search_done(self, entries: list[dict[str, Any]], gen: int) -> None:
        if gen != self._romlib_gen:
            return
        self._romlib_set_busy(False)
        self._romlib_entries = entries
        self._emit("romlib:entries", {"entries": self._format_romlib_entries(entries)})

    def _on_romlib_search_err(self, message: str, gen: int) -> None:
        if gen != self._romlib_gen:
            return
        self._romlib_set_busy(False)
        self._emit("romlib:error", {"error": message})

    def romlib_set_dest(self, dest: str) -> dict[str, Any]:
        cfg = load_config()
        cfg["gdrive_dest"] = (dest or "").strip()
        save_config(cfg)
        return {"ok": True, "dest": cfg["gdrive_dest"]}

    def romlib_pick_dest(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False}
        cfg = load_config()
        current = cfg.get("gdrive_dest") or _default_rom_dest()
        selected = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=current if os.path.isdir(current) else "")
        if not selected:
            return {"ok": False, "cancelled": True}
        path = selected[0]
        self.romlib_set_dest(path)
        return {"ok": True, "dest": path}

    def romlib_download(self, entry_id: str, dest: str, extract: bool = True) -> dict[str, Any]:
        if self._romlib_busy:
            return {"ok": False}
        entry = next((e for e in self._romlib_entries if e.get("id") == entry_id), None)
        if not entry:
            return {"ok": False, "error": tr("Please select a ROM first.")}

        dest = (dest or "").strip() or _default_rom_dest()
        try:
            os.makedirs(dest, exist_ok=True)
        except OSError as exc:
            return {"ok": False, "error": str(exc)}
        self.romlib_set_dest(dest)
        self._romlib_output_folder = ""
        self._romlib_pending_config = ""
        self._romlib_set_busy(True)
        _sweep_partials(dest, entry.get("name") or "")

        gen = self._romlib_begin()
        worker = GDriveDownloadWorker(GDriveClient(), entry, dest, extract=bool(extract))
        worker.progress_signal.connect(lambda v, g=gen: g == self._romlib_gen and self._emit("romlib:progress", {"value": v}))
        worker.status_signal.connect(lambda s, g=gen: g == self._romlib_gen and self._emit("romlib:status", {"text": s}))
        worker.speed_signal.connect(lambda s, g=gen: g == self._romlib_gen and self._emit("romlib:speed", {"text": s}))
        worker.log_signal.connect(lambda s, g=gen: g == self._romlib_gen and self._emit("romlib:status", {"text": s}))
        worker.finished_signal.connect(lambda ok, res, g=gen: self._on_romlib_output(ok, res, g))
        self._romlib_download_worker = worker
        self._emit("romlib:status", {"text": tr("Connecting to Google Drive...")})
        worker.start()
        return {"ok": True}

    def romlib_pick_local_archive(self) -> dict[str, Any]:
        if self._romlib_busy or not self._window:
            return {"ok": False}
        patterns = ";".join(f"*{ext}" for ext in ARCHIVE_EXTENSIONS)
        selected = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            file_types=(f"{tr('ROM archives')} ({patterns})",),
        )
        if not selected:
            return {"ok": False, "cancelled": True}
        path = selected[0]
        if not is_archive(path):
            return {"ok": False, "error": tr("Unsupported archive format: {0}").format(os.path.basename(path))}

        self._romlib_output_folder = ""
        self._romlib_pending_config = ""
        self._romlib_set_busy(True)
        gen = self._romlib_begin()
        worker = ArchiveExtractWorker(path)
        worker.progress_signal.connect(lambda v, g=gen: g == self._romlib_gen and self._emit("romlib:progress", {"value": v}))
        worker.status_signal.connect(lambda s, g=gen: g == self._romlib_gen and self._emit("romlib:status", {"text": s}))
        worker.finished_signal.connect(lambda ok, res, g=gen: self._on_romlib_output(ok, res, g))
        self._romlib_extract_worker = worker
        self._emit("romlib:status", {"text": tr("Extracting {0}...").format(os.path.basename(path))})
        worker.start()
        return {"ok": True}

    def _on_romlib_output(self, ok: bool, result: str, gen: int) -> None:
        if gen != self._romlib_gen:
            return
        self._romlib_set_busy(False)
        self._emit("romlib:speed", {"text": ""})
        if not ok:
            self._emit("romlib:progress", {"value": 0})
            self._emit("romlib:error", {"error": result})
            return

        if os.path.isdir(result):
            self._romlib_output_folder = result
            self._romlib_pending_config = ""
        else:
            self._romlib_pending_config = result
            self._romlib_output_folder = os.path.dirname(result)

        self._emit("romlib:progress", {"value": 100})
        self._emit(
            "romlib:ready",
            {
                "config_path": self._romlib_pending_config,
                "output_folder": self._romlib_output_folder,
                "message": (
                    tr("Extracted to {0}").format(result)
                    if os.path.isdir(result)
                    else tr("Found config: {0}").format(result)
                ),
            },
        )

    def romlib_use_in_dashboard(self) -> dict[str, Any]:
        target = self._romlib_pending_config if self._romlib_pending_config and os.path.isfile(self._romlib_pending_config) else self._romlib_output_folder
        if target and os.path.exists(target):
            return self.load_rom_path(target)
        return {"ok": False}

    def _cancel_romlib_workers(self, emit: bool = True) -> None:
        self._romlib_gen += 1
        self._retired_workers = {w for w in self._retired_workers if w.isRunning()}
        for w in (
            self._romlib_search_worker,
            self._romlib_download_worker,
            self._romlib_extract_worker,
            self._romlib_codename_worker,
        ):
            if w is None:
                continue
            cancel = getattr(w, "cancel", None)
            if callable(cancel):
                cancel()
            w.disconnect()
            if w.isRunning():
                self._retired_workers.add(w)
        if emit and not self._closing:
            self._romlib_set_busy(False)
            self._emit("romlib:speed", {"text": ""})
            self._emit("romlib:status", {"text": tr("Cancelled by user.")})
        else:
            self._romlib_busy = False

    def romlib_cancel(self) -> dict[str, Any]:
        self._cancel_romlib_workers(emit=True)
        return {"ok": True}

    # ══════════════════════════════════════════════════════════
    #  TERMINAL
    # ══════════════════════════════════════════════════════════
    def terminal_run(self, command_text: str) -> dict[str, Any]:
        if self._terminal_runner and self._terminal_runner.isRunning():
            return {"ok": False, "error": tr("Please wait for the current command to finish.")}
        cmd, err = resolve_command(self.manager, command_text)
        if not cmd:
            if err:
                self._queue_log("terminal", err)
            return {"ok": False, "error": err}

        self._queue_log("terminal", f"\n❯ {command_text.strip()}")
        self._queue_log("terminal", "─" * 40)
        self._emit("terminal:busy", {"busy": True})

        runner = CommandRunner(cmd)
        runner.output_signal.connect(lambda line: self._queue_log("terminal", line))
        runner.finished_signal.connect(self._on_terminal_finished)
        self._terminal_runner = runner
        runner.start()
        return {"ok": True}

    def _on_terminal_finished(self, rc: int) -> None:
        self._flush_logs()
        self._emit("terminal:busy", {"busy": False})
        if rc == 0:
            self._queue_log("terminal", "✔ " + tr("Done"))
        else:
            self._queue_log("terminal", "✖ " + tr("Command finished (Code: {0})").format(rc))

    def terminal_stop(self) -> dict[str, Any]:
        if self._terminal_runner and self._terminal_runner.isRunning():
            self._terminal_runner.cancel()
            self._queue_log("terminal", tr("Command stopped."))
            self._emit("terminal:busy", {"busy": False})
        return {"ok": True}

    def terminal_inspect_drop(self, file_path: str) -> dict[str, Any]:
        if not os.path.exists(file_path):
            return {"ok": False, "is_path": False, "text": file_path}
        return {"ok": True, "is_path": True, "info": inspect_dropped_file(file_path)}

    def terminal_pick_file(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False}
        selected = self._window.create_file_dialog(webview.FileDialog.OPEN)
        if not selected:
            return {"ok": False, "cancelled": True}
        return self.terminal_inspect_drop(selected[0])

    def terminal_build_drop_cmd(
        self, file_path: str, action: str, partition: str = "", dest: str = ""
    ) -> dict[str, Any]:
        return {"ok": True, "command": build_drop_command(file_path, action, partition, dest)}

    # ══════════════════════════════════════════════════════════
    #  SCRCPY
    # ══════════════════════════════════════════════════════════
    def scrcpy_refresh(self) -> dict[str, Any]:
        self._scrcpy_path = detect_scrcpy(self._app_dir)
        return {"ok": bool(self._scrcpy_path), "path": self._scrcpy_path or ""}

    def scrcpy_start(self, options: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self._scrcpy_path:
            return {"ok": False, "error": tr("Scrcpy is not installed.")}
        if self._scrcpy_proc and self._scrcpy_proc.isRunning():
            return {"ok": False, "error": tr("Scrcpy is already running. Please stop it first.")}

        adb_devices = [d for d in self.manager.get_devices() if d.get("mode") == "ADB"]
        if not adb_devices:
            return {"ok": False, "error": tr("No ADB device connected. Scrcpy requires an ADB connection.")}

        opts = options or {}
        serial = next((d["serial"] for d in adb_devices if d["serial"] == self._active_serial), adb_devices[0]["serial"])
        args = build_scrcpy_args(
            self.manager,
            max_size=str(opts.get("max_size", "default")),
            bitrate=int(opts.get("bitrate", 8)),
            stay_awake=bool(opts.get("stay_awake", False)),
            borderless=bool(opts.get("borderless", False)),
            always_top=bool(opts.get("always_top", False)),
            serial=serial,
        )

        self._emit("scrcpy:state", {"running": True})
        self._emit("scrcpy:log", {"line": tr("Starting Scrcpy...")})
        proc = ScrcpyProcess(self._scrcpy_path, args)
        proc.output_signal.connect(lambda line: self._emit("scrcpy:log", {"line": line}))
        proc.finished_signal.connect(self._on_scrcpy_done)
        self._scrcpy_proc = proc
        proc.start()
        return {"ok": True}

    def scrcpy_stop(self) -> dict[str, Any]:
        if self._scrcpy_proc and self._scrcpy_proc.isRunning():
            self._scrcpy_proc.cancel()
            self._emit("scrcpy:log", {"line": tr("Scrcpy stopped.")})
        self._emit("scrcpy:state", {"running": False})
        return {"ok": True}

    def _on_scrcpy_done(self, rc: int) -> None:
        self._emit("scrcpy:state", {"running": False})
        msg = tr("Scrcpy finished.") if rc == 0 else tr("Scrcpy exited (Code: {0})").format(rc)
        self._emit("scrcpy:log", {"line": msg})

    def scrcpy_open_downloads(self) -> dict[str, Any]:
        return self.open_external_url(SCRCPY_RELEASES_URL)

    # ══════════════════════════════════════════════════════════
    #  DRIVERS
    # ══════════════════════════════════════════════════════════
    def driver_install(self) -> dict[str, Any]:
        if sys.platform != "win32":
            return {"ok": False, "error": tr("This USB Driver installation feature is only supported on Windows.")}
        if self._driver_installer and self._driver_installer.isRunning():
            return {"ok": False, "error": tr("Please wait.")}
        self._emit("driver:busy", {"busy": True, "progress": 0})
        worker = DriverInstallWorker(self._app_dir)
        worker.log_signal.connect(lambda line: self._emit("driver:log", {"line": line}))
        worker.progress_signal.connect(lambda pct: self._emit("driver:progress", {"value": pct}))
        worker.finished_signal.connect(self._on_driver_install_done)
        self._driver_installer = worker
        worker.start()
        return {"ok": True}

    def _on_driver_install_done(self, ok: bool, msg: str) -> None:
        self._emit("driver:busy", {"busy": False, "progress": 100 if ok else 0})
        self._emit("driver:done", {"ok": ok, "message": msg})

    def driver_check(self) -> dict[str, Any]:
        if sys.platform != "win32":
            return {"ok": False, "error": tr("This USB Driver installation feature is only supported on Windows.")}
        if self._driver_checker and self._driver_checker.isRunning():
            return {"ok": False}
        self._emit("driver:checking", {"checking": True})
        self._emit("driver:log", {"line": tr("🔍 Checking for Android drivers..."), "clear": True})
        worker = DriverCheckWorker()
        worker.result_signal.connect(self._on_driver_check_done)
        self._driver_checker = worker
        worker.start()
        return {"ok": True}

    def _on_driver_check_done(self, result: str) -> None:
        self._emit("driver:checking", {"checking": False})
        self._emit("driver:log", {"line": result, "clear": True})

    # ══════════════════════════════════════════════════════════
    #  SETTINGS (PLATFORM TOOLS)
    # ══════════════════════════════════════════════════════════
    def settings_verify_tools(self) -> dict[str, Any]:
        status = self._tools_status()
        self.monitor._last = None
        return status

    def settings_pick_platform_tools(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False}
        selected = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        if not selected:
            return {"ok": False, "cancelled": True}
        path = selected[0]
        cfg = load_config()
        cfg["platform_tools_path"] = path
        save_config(cfg)
        self.monitor._last = None
        status = self._tools_status()
        self._emit("tools:updated", status)
        return {"ok": True, "tools": status}

    def settings_download_platform_tools(self) -> dict[str, Any]:
        if self._pt_downloader and self._pt_downloader.isRunning():
            return {"ok": False, "error": tr("Please wait.")}
        self._emit("pt:progress", {"active": True, "value": 0, "status": tr("Connecting...")})
        dl = PlatformToolsDownloader(dest_dir=self.manager._app_dir)
        dl.progress_signal.connect(lambda v: self._emit("pt:progress", {"active": True, "value": v}))
        dl.status_signal.connect(lambda s: self._emit("pt:progress", {"active": True, "status": s}))
        dl.finished_signal.connect(self._on_pt_download_done)
        self._pt_downloader = dl
        dl.start()
        return {"ok": True}

    def _on_pt_download_done(self, ok: bool, msg: str) -> None:
        if ok:
            cfg = load_config()
            cfg["platform_tools_path"] = msg
            save_config(cfg)
            self.monitor._last = None
            status = self._tools_status()
            self._emit("tools:updated", status)
            self._emit("pt:done", {"ok": True, "tools": status, "message": tr("Platform Tools installed successfully.")})
        else:
            self._emit("pt:done", {"ok": False, "message": msg})

    # ══════════════════════════════════════════════════════════
    #  CLEANUP
    # ══════════════════════════════════════════════════════════
    def cleanup(self) -> None:
        with self._cleanup_lock:
            if self._cleaned_up:
                return
            self._cleaned_up = True
            self._prepare_close()

            try:
                language_notifier.language_changed.disconnect(self._on_language_changed)
            except Exception:
                pass
            try:
                self.monitor.devices_signal.disconnect()
            except Exception:
                pass

            self._cancel_romlib_workers(emit=False)

            candidates = [
                self._info_worker,
                self._pt_downloader,
                self._flash_worker,
                self._extract_worker,
                self._reboot_waiter,
                self._terminal_runner,
                self._scrcpy_proc,
                self._driver_checker,
                self._driver_installer,
                *list(self._retired_workers),
            ]
            seen_ids: set[int] = set()
            running: list[WorkerThread] = []
            for w in candidates:
                if w is None or id(w) in seen_ids:
                    continue
                seen_ids.add(id(w))
                try:
                    w.disconnect()
                except Exception:
                    pass
                if w.isRunning():
                    cancel = getattr(w, "cancel", None)
                    if callable(cancel):
                        try:
                            cancel()
                        except Exception:
                            pass
                    running.append(w)

            if self.monitor.isRunning():
                self.monitor.wait(400)

            deadline = time.monotonic() + 1.5
            for w in running:
                if not w.isRunning():
                    continue
                remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
                if remaining_ms == 0:
                    break
                w.wait(remaining_ms)

            if self._run_log is not None:
                self._finish_run_log("aborted", "Application closed during flash.")

            edl_temp = os.path.join(tempfile.gettempdir(), "ntflashtool_edl")
            if os.path.exists(edl_temp):
                shutil.rmtree(edl_temp, ignore_errors=True)

            usb_dir = os.path.join(self._app_dir, "usb_driver")
            if os.path.exists(usb_dir):
                shutil.rmtree(usb_dir, ignore_errors=True)
