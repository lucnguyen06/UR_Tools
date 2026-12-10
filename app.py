"""UR Tools v2 entrypoint (PyWebView + React UI + pure-Python core)."""
import os
import socket
import sys
import tempfile

import webview

from bridge.api import AppApi
from core.adb_fastboot import load_config
from core.translator import init_translator

# Ẩn cửa sổ CMD trên Windows khi khởi chạy qua python.exe
if sys.platform == "win32":
    try:
        import ctypes

        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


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
    if sys.platform == "win32":
        root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        path = os.path.join(root, "URTools", "webview2")
    else:
        path = os.path.join(os.path.expanduser("~"), ".cache", "URTools", "webview2")
    try:
        os.makedirs(path, exist_ok=True)
        if os.access(path, os.W_OK):
            return path
    except OSError:
        pass
    fallback = os.path.join(tempfile.gettempdir(), "urtools_webview2")
    os.makedirs(fallback, exist_ok=True)
    return fallback


def _pick_free_port() -> int | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])
    except OSError:
        return None


def _resolve_window_icon(base: str, platform: str | None = None) -> str | None:
    plat = sys.platform if platform is None else platform
    candidates = ("logo.ico", "logo.png") if plat == "win32" else ("logo.png", "logo.ico")
    for name in candidates:
        path = os.path.join(base, name)
        if os.path.isfile(path):
            return path
    return None


def main() -> None:
    init_translator()
    base = _base_dir()
    entry_url = _resolve_web_entry(base)

    icon_path = _resolve_window_icon(base)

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
        webview.start(
            http_server=True,
            http_port=_pick_free_port(),
            private_mode=False,
            storage_path=_webview_storage_dir(),
            icon=icon_path,
        )
    finally:
        api.cleanup()


if __name__ == "__main__":
    main()
