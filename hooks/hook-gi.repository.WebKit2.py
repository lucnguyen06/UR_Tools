"""PyInstaller hook for GTK WebKit2 (pywebview Linux backend)."""
from PyInstaller.utils.hooks.gi import GiModuleInfo

binaries, datas, hiddenimports = [], [], []
for version in ("4.1", "4.0"):
    module_info = GiModuleInfo("WebKit2", version)
    if module_info.available:
        binaries, datas, hiddenimports = module_info.collect_typelib_data()
        break
