# Tasks: UR Tools v2

## Phase 1: Spec Kit & Product Context
- [x] Initialize `.specify/` via `specify init`
- [x] Author `.specify/memory/constitution.md`
- [x] Author `.specify/specs/001-nt-flash-tools-v2/spec.md`
- [x] Author `.specify/specs/001-nt-flash-tools-v2/plan.md`
- [x] Author `PRODUCT.md`

## Phase 2: Pure-Python Backend Refactoring (`core/` & `bridge/`)
- [x] Update `requirements.txt` and install `pywebview>=6.0.0` in `.venv`
- [x] Create `core/events.py` (`Signal`, `WorkerThread`)
- [x] Decouple `device_monitor.py`, `downloader.py`, `flash_worker.py`, `archive.py`, `gdrive.py`, `translator.py` from `PyQt6` and expand bilingual translations
- [x] Extract `core/rom_planner.py`, `core/terminal_runner.py`, `core/scrcpy_service.py`, `core/driver_service.py`, `core/otp_service.py`
- [x] Implement `bridge/api.py`, rewrite `app.py`, update `build.py`, remove legacy `ui/`, update `.gitignore`

## Phase 3: Pro Hardware / Dev Utility Web UI (`web/`)
- [x] Scaffold `web/` (`package.json`, `vite.config.ts`, `tsconfig.json`, `index.html`, `public/logo.svg`) and install npm dependencies
- [x] Implement design system CSS (`tokens.css`, `app.css`) with Dark-first & Light themes and Operate-mode craft floor
- [x] Implement `bridge/client.ts`, `types.ts`, `i18n/useI18n.tsx`, `components/TopHardwareBar.tsx`, `components/Sidebar.tsx`, `components/Modals.tsx`
- [x] Implement all 6 pages (`DashboardPage.tsx`, `RomLibraryPage.tsx`, `TerminalPage.tsx`, `ScrcpyPage.tsx`, `DriversPage.tsx`, `SettingsPage.tsx`) and `App.tsx`

## Phase 4: Verification, Design Audit & Launch
- [x] Write & run `tests/test_core_refactor.py` (all 10 tests green)
- [x] Verify zero `PyQt6`/`qfluentwidgets` imports in runtime code
- [x] Run `npm.cmd run build` (`tsc --noEmit && vite build`) cleanly
- [x] Run Impeccable mechanical detector and resolve findings
- [x] Write `DESIGN.md` and `.impeccable/design.json`
- [x] Launch `app.py` via `.venv\Scripts\python.exe` and verify clean startup

## Phase 5: Shutdown Responsiveness & Lifecycle Fix
- [x] Fix `DeviceMonitor` `_running` attribute collision and interruptible wait in `core/device_monitor.py`
- [x] Make close handling non-blocking, async-emit `app:confirm_close`, make `RebootWaiter` interruptible, and make `cleanup()` idempotent in `bridge/api.py`
- [x] Use `private_mode=False`, dedicated `storage_path`, dynamic `http_port`, and `finally: api.cleanup()` in `app.py`
- [x] Add regression tests for `DeviceMonitor`, `RebootWaiter`, and `AppApi` shutdown lifecycle in `tests/test_core_refactor.py`
- [x] Verify unit tests, real PyWebView `WM_CLOSE` timing, and frontend build pass
- [x] Fix startup device telemetry race (`sync_ui_ready`, early event replay in `client.ts`, `TopHardwareBar` offline guard)
- [x] Move sidebar `Terminal` entry to footer `CMD` button opening native CMD in `platform-tools` (`open_cmd`)
- [x] Persist per-run flash logs to `<app_dir>/logs/` (`core/log_store.py`) and upgrade sidebar `Logs` modal into a Run History Log Viewer
- [x] Separate `client_secret.json` from `config.json`, protect secret JSONs in `.gitignore`, add OAuth 2.0 PKCE loopback `core.tokenstore login` flow + unit tests, and run interactive browser sign-in to update `token.enc`
- [x] Update ROM_FOLDER_ID in bridge/api.py to 1hxTHOs5ua7Q5uWs236hGW_6X7jxaifKq and verify Drive access with new token.enc
- [x] Upgrade recursive OS-subfolder Drive search, OS version extraction & sorting (`core/gdrive.py`), query OS filters (`bridge/api.py`), and `OS` column + quick filter pills in `RomLibraryPage.tsx` with tests in `tests/test_core_refactor.py`
- [x] Make `build.py` cross-platform (Windows, Linux GTK WebKit2 hook, macOS Cocoa `.app` bundle extras), fix headless terminal test in `tests/test_core_refactor.py`, and add `.github/workflows/build.yml` for multi-OS CI & release builds
- [x] Fix `WorkerThread.start()`/`wait()` thread-publication race in `core/events.py` and synchronize `_maybe_fetch_device_info` in `bridge/api.py` with regression test in `tests/test_core_refactor.py`
- [x] Stub `ADBFastbootManager` in `test_bridge_state_and_language_sync` so unit tests never spawn orphan `adb.exe`, and stop lingering `adb.exe` before replacing `platform-tools` in `.github/workflows/build.yml`
- [x] Stop excluding `unittest` in `build.py` (required at runtime by `pyparsing.testing` via `httplib2`/`googleapiclient`) and add exclude-compatibility regression test in `tests/test_core_refactor.py`
- [x] Prune unused `googleapiclient` discovery cache JSONs in `build.py` (keep `drive.v3.json`), add `scripts/upload_telegram.py` with auto-split for >49 MiB archives + tests, and add `notify_telegram` job to `.github/workflows/build.yml`
- [x] Enable Linux `--strip`, prune unused Ubuntu icon/cursor themes in `build.py`, and package Linux release as `.tar.xz` in `.github/workflows/build.yml` so Telegram receives a single unsplit Linux archive
- [x] Generate transparent circular HyperUR logo assets (`logo.png`, `logo.ico`, `logo.icns`, `web/public/logo.png`), fit circular badge styling in `Sidebar.tsx`/`app.css`, and wire cross-platform app & PyInstaller icons in `app.py`/`build.py`
