# Implementation Plan: UR Tools v2

**Spec**: `.specify/specs/001-nt-flash-tools-v2/spec.md`  
**Date**: 2026-12-10  

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                       PyWebView 6 Native Window                         │
│   Edge WebView2 + Win32 Dark Titlebar + Close Guard + Full-Path DnD     │
├─────────────────────────────────────────────────────────────────────────┤
│  web/ (React 19 + TypeScript + Vite Offline Bundle + Lucide + Fonts)    │
│  ├─ TopHardwareBar (Persistent Telemetry + Device Selector + Reboot)    │
│  ├─ Sidebar (Collapsible Nav + Live Job Pills + Theme/Lang Quick Bar)   │
│  ├─ Pages: Dashboard | ROM Library | Terminal | Scrcpy | Drivers | Set  │
│  └─ Modals: Confirm Flash, Mode Switch, LK Warn, Error, OTP, Drop, Exit │
├────────────────────────────── IPC (js_api + __ntflash_emit) ────────────┤
│  bridge/api.py (AppApi coordinator, event batching, file dialogs, DnD)  │
├─────────────────────────────────────────────────────────────────────────┤
│  core/ (Pure Python 3.12 — ZERO PyQt6 dependencies)                     │
│  ├─ events.py (Signal + WorkerThread over threading.Thread)             │
│  ├─ adb_fastboot.py, device_monitor.py, downloader.py, flash_worker.py  │
│  ├─ archive.py, gdrive.py, tokenstore.py, translator.py                 │
│  └─ New deep modules: rom_planner.py, terminal_runner.py,               │
│     scrcpy_service.py, driver_service.py, otp_service.py                │
└─────────────────────────────────────────────────────────────────────────┘
```

## Module Design & Deep Seams (`codebase-design`)

1. **`core/events.py`**: Provides `Signal` and `WorkerThread` so all existing workers (`DeviceMonitor`, `FlashWorker`, `ArchiveExtractWorker`, `PlatformToolsDownloader`, `GDriveScanWorker`, `GDriveSearchWorker`, `GDriveDownloadWorker`, `_LanguageNotifier`) run purely on Python `threading.Thread` without `PyQt6`.
2. **`core/rom_planner.py`**: Encapsulates `.install` config parsing, folder ROM heuristics, image scanning & deduplication, codename prefix matching, option-based partition filtering, brand/mode validation, and Xiaomi/OPLUS flash step planning behind clean functions taking dataclasses and returning plain dicts/lists.
3. **`core/terminal_runner.py` / `core/scrcpy_service.py` / `core/driver_service.py` / `core/otp_service.py`**: Decouple non-UI process orchestration, command resolution, and network services from UI widgets.
4. **`bridge/api.py`**: Single clean boundary between Python workers and the Web UI. Emits batched JSON events via `window.run_js("window.__ntflash_emit(...)")` (with async `_emit_async` when triggered from UI-thread callbacks), handles native file/folder/save dialogs, native PyWebView `DOMEventHandler` drag-and-drop full-path resolution, non-blocking `_on_window_closing` + idempotent post-close `cleanup()`, interruptible `DeviceMonitor` & `RebootWaiter`, and close confirmation when flashing. Paired with `app.py` running `private_mode=False` against a dedicated `storage_path` and dynamically picked `http_port` for fast WebView2 teardown.
5. **`web/`**: Self-contained React + TypeScript application built with Vite (`base: './'`) into `web/dist/` using CSS custom property tokens (`tokens.css`) and structured Operate-mode hardware utility styles (`app.css`).

## Verification Plan
- **Unit tests**: `tests/test_core_refactor.py` testing `Signal`/`WorkerThread`, `DeviceMonitor` interruptible stop, `RebootWaiter` interruptible cancel, `rom_planner` (Xiaomi/OPLUS plans, skip flags, codename matching, LK detection, scan order), `terminal_runner` (command splitting, drop inspection/building), and `AppApi` state/i18n/theme/non-blocking close & idempotent cleanup without PyQt6.
- **Dependency hygiene**: Scan `core/`, `bridge/`, `app.py`, `build.py` to confirm zero `PyQt6` or `qfluentwidgets` references remain.
- **Frontend build & detector**: `npm.cmd run build` (`tsc --noEmit && vite build`) + Impeccable `detect --json` check on CSS/HTML.
- **Runtime smoke launch & shutdown timing**: Verify real PyWebView `WM_CLOSE` (both idle and during active flash + `force_close_app`) exits cleanly without UI-thread deadlocks or teardown lag.
- **OAuth token generation (`core/tokenstore.py`)**: Support zero-dependency OAuth 2.0 PKCE loopback login (`python -m core.tokenstore login`) converting Desktop `client_secret.json` into encrypted `token.enc` and verifying via Drive API `about.get`, covered by unit tests in `tests/test_core_refactor.py`.
- **Recursive OS-subfolder ROM discovery (`core/gdrive.py`, `RomLibraryPage.tsx`)**: Recursively traverse OS version subfolders inside codename folders (skipping `Source`), extract normalized `os_version`, sort higher OS versions / newer modified timestamps first, support `codename os2` query filters, and render `OS` badges + quick filter pills in ROM Library.
