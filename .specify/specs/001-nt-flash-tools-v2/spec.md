# Feature Specification: UR Tools v2 (PyWebView + Pro Hardware Utility UI)

**Feature Branch**: `001-nt-flash-tools-v2`  
**Created**: 2026-12-10  
**Status**: Approved for Implementation  

## User Scenarios & Testing

### User Story 1 — Persistent Hardware Telemetry & Quick Reboot (Priority: P1)
As a technician flashing Android devices, I need to see live USB connection state, device name, codename, serial, ADB/Fastboot/FastbootD mode, bootloader lock state, and A/B slot across every page of the app, and trigger Quick Reboots without switching back to the Dashboard.

**Acceptance Scenarios**:
1. **Given** no device is connected, **When** the app starts, **Then** the top hardware telemetry bar displays `Device disconnected` (`Offline`), disables Quick Reboot actions, and polls USB every 1s in the background.
2. **Given** one or more Android devices connect over USB, **When** `DeviceMonitor` detects them, **Then** the telemetry bar updates automatically with live device info, lets the user switch between multiple connected devices via a dropdown, enables click-to-copy serial, and enables `System`, `Bootloader`, `Recovery`, and `Fastbootd` quick reboot actions plus manual Refresh.
3. **Given** ADB/Fastboot binaries are missing, **When** the app loads, **Then** the telemetry bar shows a concise inline warning link routing directly to Settings.

### User Story 2 — Dashboard ROM Loading, Planning & Safe Flashing (Priority: P1)
As a technician, I want a focused 2-column flash workbench where I can drag-and-drop or browse a `.install` config, `.zip`/`.7z`/`.tar.*` archive, or extracted ROM folder, inspect metadata and partitions with live skip filtering, configure options, monitor real-time step progress + sparse partition chunks + elapsed time, and view color-coded streaming logs.

**Acceptance Scenarios**:
1. **Given** a `.install` config or ROM archive or folder is loaded (via Browse, Drag & Drop, or "Use in Dashboard" from ROM Library), **When** parsed by `core/rom_planner.py`, **Then** the ROM Package Inspector displays file name, brand (`XIAOMI`/`OPLUS`), codename match indicator against the connected device, ROM metadata, total size, selected partition count, and an expandable Partition Queue showing which partitions are active vs skipped.
2. **Given** flash options (`Wipe Data`, `Erase FRP`, `Skip Firmware`, `Skip LK`, `Skip Preloader`, `Auto Reboot`, and for OPLUS: `Fix Fake Lock State`, `Fix FastbootD`), **When** toggled, **Then** `Erase FRP` is disabled and unchecked whenever `Wipe Data` is unchecked, OPLUS fix options only appear when `brand == "oplus"`, and the partition queue + button count update immediately.
3. **Given** the user clicks `Start Flash ROM`, **When** preflight runs, **Then** it performs a live `get_devices()` check, validates codename matching (hard error for Xiaomi/others, warning prefix for OPLUS), prompts confirmation with partition count and Clean Flash warning, enforces mode rules (auto-reboot from ADB to Bootloader, or prompt Bootloader/FastbootD switch), warns on LK partitions if not skipped, executes `FlashWorker` on a background thread with step-by-step progress + sparse progress (`part N/M`) + batch logs, handles mid-flash step errors via Continue/Stop modal, and supports Copy/Clear/Export `.txt` log (`YYYY-MM-DD_HH-MM-SS_<codename>.txt`).
4. **Given** a flash is actively running, **When** the user clicks the window close button (`X`), **Then** closing is intercepted and requires 2 consecutive confirmations before aborting and exiting.

### User Story 3 — ROM Library (Google Drive Search, Download & Extract) (Priority: P2)
As a technician, I want to detect the connected device's codename or type one manually, search the fixed Google Drive ROM repository (`1AyblSimZU3gz9GlsA62UMuyQJFCeYGN8`), filter results, download with real-time speed/ETA/progress, auto-extract archives, and load the result into Dashboard in one click.

**Acceptance Scenarios**:
1. **Given** a user clicks `Detect from device`, **When** a device is connected, **Then** `DeviceCodenameWorker` populates the codename input and automatically starts `GDriveSearchWorker`.
2. **Given** search results appear, **When** typing in the filter input, **Then** entries filter instantaneously by filename and path.
3. **Given** a selected ROM, **When** clicking `Download & Extract`, **Then** `GDriveDownloadWorker` downloads and extracts into the configured destination folder showing progress %, MB/s speed, and ETA, supports immediate `Cancel` (cleaning up `.part` files), and reveals `Open folder` and `Use in Dashboard` buttons upon completion.
4. **Given** a local `.zip`/`.7z`/`.tar.*` archive, **When** selecting `Select ROM archive and extract`, **Then** `ArchiveExtractWorker` extracts it and provides `Open folder` and `Use in Dashboard`.

### User Story 4 — Interactive ADB/Fastboot Terminal with File Drop Actions (Priority: P2)
As a technician, I want an ADB/Fastboot terminal with quick diagnostic command chips, `↑`/`↓` command history, real-time streaming output, stop control, and file drag-and-drop/browse that opens a Drop Action dialog (`fastboot flash`, `fastboot boot`, `adb sideload`, `fastboot update`, `adb install -r`, `adb push`, or insert quoted path).

### User Story 5 — Scrcpy, USB Drivers & Settings (Priority: P3)
As a technician, I want to mirror connected ADB devices via Scrcpy (max size presets, bitrate 1–32 Mbps, stay awake, borderless, always on top), download/install Google USB Driver with Admin elevation & check existing drivers via `pnputil`, and configure Platform Tools path / auto-download, Theme (`Dark`, `Light`, `System`), and Language (`vi`, `en`) with instant live updates.

## Edge Cases
- Window drag-and-drop MUST resolve real local Windows file paths (`pywebviewFullPath`) rather than browser fake paths.
- Cancelling a stalled Google Drive search or download MUST unlock the UI immediately via generation tokens (`_gen`) while retiring background threads safely.
- App startup MUST render dark `#0B0D10` or light `#F3F5F8` window background immediately according to `config.json` without a bright white flash.
- Non-Windows platforms disable Driver installation/check gracefully with an explanatory message.
