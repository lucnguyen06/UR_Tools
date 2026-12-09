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
