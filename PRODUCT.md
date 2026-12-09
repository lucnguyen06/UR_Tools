# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

PyWebView 6 desktop host (`app.py` + `bridge/api.py`) rendering an offline-bundled React 19 + TypeScript + Vite UI (`web/dist/`) backed by pure-Python `core/` services and packaged via PyInstaller.

## Users

Android technicians, ROM modders, and device repair engineers working at Windows/desktop repair benches who flash Xiaomi/HyperOS and OPLUS firmware, diagnose devices over ADB/Fastboot, mirror screens with Scrcpy, and provision USB drivers.

## Product Purpose

UR Tools provides a fast, fault-tolerant desktop workbench to detect connected Android hardware in real time, download or extract verified ROM packages, configure flash safety flags, execute Xiaomi/OPLUS partition flashing step by step with live sparse chunk telemetry, and run diagnostics without risking accidental device bricks.

## Positioning

Unlike generic command-line flash scripts or bloated PyQt wrappers, UR Tools pairs deterministic Xiaomi/OPLUS flash safety planning (real-time device re-check, codename mismatch guards, FastbootD `-cow` cleanup, LK partition warnings, 2-step close protection) with an always-visible USB hardware telemetry bar and offline-first speed.

## Operating Context

Used on repair-bench Windows PCs under varied workshop lighting, frequently with multiple USB cables connected, high-stakes flashing windows lasting minutes, and continuous log monitoring. Both Dark-first (default low-glare hardware workbench) and Light modes plus bilingual Vietnamese (`vi`, default) and English (`en`) UI switching are first-class requirements.

## Capabilities and Constraints

- **Pages**: Dashboard (Flash workbench), ROM Library (Google Drive search/download + local archive extraction), Terminal (ADB/Fastboot + file drop actions), Scrcpy (screen mirroring), Drivers (Google USB Driver install/verify), Settings (Platform Tools path/download, Theme, Language).
- **Offline Runtime**: All fonts (`Be Vietnam Pro`, `JetBrains Mono`), icons (`lucide-react`), and frontend bundles MUST ship offline inside `web/dist/` for PyInstaller packaging.
- **No Unverified Claims**: Do not invent benchmarks, remote cloud accounts, or unsupported chipsets beyond the implemented ADB/Fastboot, OPLUS/Xiaomi, Scrcpy, and Google Drive workflows.

## Brand Commitments

- **Product Name**: UR Tools
- **Existing Logo**: `logo.svg` / `logo.ico` / `logo.png` (electric blue rounded tile with glowing white lightning bolt) — preserved as the app brand mark.
- **Aesthetic Direction (Confirmed)**: Pro Hardware / Dev Utility (crisp precision UI inspired by Linear / Nothing, Dark-first + Light support, clear hardware metrics and progress telemetry, priority on Dashboard & Flash workbench).

## Evidence on Hand

- `core/` pure-Python/worker modules (`adb_fastboot.py`, `archive.py`, `flash_worker.py`, `gdrive.py`, `downloader.py`, `device_monitor.py`, `tokenstore.py`, `translator.py`).
- `logo.svg`, `logo.ico`, `logo.png`, `token.enc`, `rclone.conf`, `build.py`.

## Product Principles

1. **Hardware State Always Visible**: Device connection, mode (`ADB`/`FASTBOOT`/`FASTBOOTD`), bootloader lock state, and quick reboots stay pinned across every screen.
2. **Safety Over Convenience**: Real-time USB checks, codename validation, LK warnings, and double-confirm exit during flash never get hidden or bypassed silently.
3. **Dense Precision Over Decoration**: Use tabular numerals, monospace exclusively for technical telemetry/paths/logs, and concise action labels.
4. **Zero Blocking**: USB polling, Google Drive transfers, archive extraction, and flashing never freeze the interface and always support cancellation.

## Accessibility & Inclusion

- High-contrast text (`>= 4.5:1` body, `>= 3:1` large text) in both Dark and Light themes.
- Full keyboard navigation, visible focus rings, and `prefers-reduced-motion` support.
- Instant live language switching between Vietnamese (`vi`) and English (`en`).
