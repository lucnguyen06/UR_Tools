"""UR Tools v2 entrypoint (PyWebView + React UI + pure-Python core)."""
import os
import sys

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


def main() -> None:
    init_translator()
    base = _base_dir()
    entry_url = _resolve_web_entry(base)

    icon_path = os.path.join(base, "logo.ico")
    if not os.path.isfile(icon_path):
        icon_path = None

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

    webview.start(
        http_server=True,
        icon=icon_path,
    )


if __name__ == "__main__":
    main()
