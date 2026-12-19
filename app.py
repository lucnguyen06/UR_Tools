"""UR Tools v2 entrypoint (PyWebView + React UI + pure-Python core)."""
import logging
import os
import sys
import tempfile
import traceback
import webbrowser

import webview

from bridge.api import AppApi
from core.adb_fastboot import load_config
from core.translator import init_translator

WEBVIEW2_RUNTIME_GUID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
WEBVIEW2_DOWNLOAD_URL = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
_MAX_STARTUP_LOG_BYTES = 1024 * 1024

# Ẩn cửa sổ CMD trên Windows khi khởi chạy qua python.exe
if sys.platform == "win32":
    try:
        import ctypes

        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


def _app_data_dir() -> str:
    if sys.platform == "win32":
        root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        path = os.path.join(root, "URTools")
    else:
        path = os.path.join(os.path.expanduser("~"), ".cache", "URTools")
    try:
        os.makedirs(path, exist_ok=True)
        return path
    except OSError:
        fallback = os.path.join(tempfile.gettempdir(), "URTools")
        os.makedirs(fallback, exist_ok=True)
        return fallback


def _setup_startup_log() -> str:
    log_path = os.path.join(_app_data_dir(), "startup.log")
    try:
        if os.path.isfile(log_path) and os.path.getsize(log_path) > _MAX_STARTUP_LOG_BYTES:
            os.remove(log_path)
    except OSError:
        pass
    try:
        handler = logging.FileHandler(log_path, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
        root = logging.getLogger()
        if not any(
            isinstance(h, logging.FileHandler) and os.path.normcase(getattr(h, "baseFilename", "")) == os.path.normcase(log_path)
            for h in root.handlers
        ):
            root.addHandler(handler)
            if root.level == logging.NOTSET or root.level > logging.INFO:
                root.setLevel(logging.INFO)
    except OSError:
        pass
    return log_path


def _is_writable_dir(path: str) -> bool:
    try:
        os.makedirs(path, exist_ok=True)
        fd, probe = tempfile.mkstemp(prefix=".urtools_probe_", dir=path)
        os.close(fd)
        os.remove(probe)
        return True
    except OSError:
        return False


def _get_webview2_version(winreg_mod=None) -> str | None:
    if winreg_mod is None:
        if sys.platform != "win32":
            return None
        import winreg as winreg_mod  # type: ignore[no-redef]

    subkey_machine_wow = rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_RUNTIME_GUID}"
    subkey_machine = rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_RUNTIME_GUID}"
    subkey_user = rf"Software\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_RUNTIME_GUID}"
    candidates = (
        (winreg_mod.HKEY_LOCAL_MACHINE, subkey_machine_wow),
        (winreg_mod.HKEY_LOCAL_MACHINE, subkey_machine),
        (winreg_mod.HKEY_CURRENT_USER, subkey_user),
    )
    for hive, subkey in candidates:
        try:
            with winreg_mod.OpenKey(hive, subkey, 0, winreg_mod.KEY_READ) as key:
                version, _ = winreg_mod.QueryValueEx(key, "pv")
                text = str(version or "").strip()
                if text and text != "0.0.0.0":
                    return text
        except OSError:
            continue
    return None


def _show_native_error(title: str, message: str, open_url: str | None = None) -> None:
    if sys.platform == "win32":
        try:
            import ctypes

            MB_ICONERROR = 0x10
            MB_ICONWARNING = 0x30
            MB_OK = 0x00
            MB_YESNO = 0x04
            IDYES = 6
            flags = (MB_ICONWARNING | MB_YESNO) if open_url else (MB_ICONERROR | MB_OK)
            res = ctypes.windll.user32.MessageBoxW(None, message, title, flags)
            if open_url and res == IDYES:
                webbrowser.open(open_url)
            return
        except Exception:
            pass
    sys.stderr.write(f"{title}\n{message}\n")


def _format_startup_error(exc: Exception, log_path: str) -> str:
    text = f"{exc}\n{traceback.format_exc()}"
    if "Python.Runtime.Loader.Initialize" in text:
        return (
            "Không thể nạp Python.Runtime.dll (bị Windows chặn hoặc thiếu .NET Framework).\n\n"
            "Cách khắc phục:\n"
            "1. Chuột phải file .zip vừa tải → Properties → tick 'Unblock' → giải nén lại.\n"
            "   Hoặc mở PowerShell trong thư mục URTools và chạy:\n"
            "   Get-ChildItem -Recurse . | Unblock-File\n"
            "2. Đảm bảo máy đã cài .NET Framework 4.8 và antivirus không chặn DLL.\n\n"
            f"Log: {log_path}"
        )
    return f"UR Tools không thể khởi động:\n{exc}\n\nLog: {log_path}"


def _base_dir() -> str:
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _resolve_web_entry(base: str) -> str:
    dist_index = os.path.join(base, "web", "dist", "index.html")
    if os.path.isfile(dist_index):
        return dist_index
    raise FileNotFoundError(
        f"Web UI build not found at '{dist_index}'. Run 'npm.cmd run build' inside 'web/'."
    )


def _startup_bg_color() -> str:
    theme = load_config().get("theme", "Dark")
    if theme == "Light":
        return "#F3F5F8"
    return "#000000"


def _webview_storage_dir() -> str:
    path = os.path.join(_app_data_dir(), "webview2")
    if _is_writable_dir(path):
        return path
    fallback = os.path.join(tempfile.gettempdir(), "urtools_webview2")
    os.makedirs(fallback, exist_ok=True)
    return fallback


def _resolve_window_icon(base: str, platform: str | None = None) -> str | None:
    plat = sys.platform if platform is None else platform
    candidates = ("logo.ico", "logo.png") if plat == "win32" else ("logo.png", "logo.ico")
    for name in candidates:
        path = os.path.join(base, name)
        if os.path.isfile(path):
            return path
    return None


def main() -> None:
    log_path = _setup_startup_log()
    try:
        init_translator()
        base = _base_dir()
        entry_url = _resolve_web_entry(base)
        icon_path = _resolve_window_icon(base)
        storage_path = _webview_storage_dir()

        logging.info(
            "Starting UR Tools (platform=%s, frozen=%s, entry=%s, storage=%s)",
            sys.platform,
            getattr(sys, "frozen", False),
            entry_url,
            storage_path,
        )

        start_kwargs: dict[str, object] = {
            "http_server": True,
            "private_mode": False,
            "storage_path": storage_path,
            "icon": icon_path,
        }
        if sys.platform == "win32":
            wv2_version = _get_webview2_version()
            logging.info("WebView2 Runtime version: %s", wv2_version or "NOT FOUND")
            if not wv2_version:
                _show_native_error(
                    "UR Tools — Thiếu WebView2 Runtime",
                    (
                        "Máy tính chưa cài Microsoft Edge WebView2 Runtime nên UR Tools "
                        "không thể hiển thị giao diện.\n\n"
                        "Bạn có muốn mở trang tải WebView2 Evergreen Bootstrapper "
                        "chính thức từ Microsoft ngay bây giờ không?"
                    ),
                    open_url=WEBVIEW2_DOWNLOAD_URL,
                )
                return
            start_kwargs["gui"] = "edgechromium"

        api = AppApi()
        window = webview.create_window(
            title="UR Tools",
            url=entry_url,
            js_api=api,
            width=1240,
            height=780,
            min_size=(960, 620),
            background_color=_startup_bg_color(),
            text_select=True,
        )
        if window is not None:
            api.attach_window(window)

        try:
            webview.start(**start_kwargs)
        finally:
            api.cleanup()
    except Exception as exc:
        logging.exception("Fatal startup error")
        _show_native_error("UR Tools — Lỗi khởi động", _format_startup_error(exc, log_path))
        sys.exit(1)


if __name__ == "__main__":
    main()
