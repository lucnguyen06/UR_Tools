# UR Tools v2 Constitution

## Core Principles

### I. Pure-Python Core, Zero UI-Framework Coupling
All Android flashing, device monitoring, ROM planning, archive extraction, Google Drive downloading, Terminal command execution, Scrcpy control, Windows USB driver installation, OTP verification, and translation logic MUST reside in pure-Python `core/` modules. `core/` and `bridge/` MUST NOT import `PyQt6`, `qfluentwidgets`, or any desktop toolkit UI library.

### II. Thin Bridge Seam & Offline Web Shell
The UI runs inside **PyWebView 6** rendering a locally built React + TypeScript bundle (`web/dist/`). All web fonts, icons, styles, and scripts MUST be bundled offline (zero CDN runtime dependencies). The Python bridge (`bridge/api.py`) exposes explicit, serializable methods and streams asynchronous worker events cleanly without blocking the UI thread.

### III. Non-Negotiable Flashing Safety Guards
Flashing Android partitions carries brick risk. The tool MUST preserve every hardware safety check:
- Real-time device verification (`manager.get_devices()`) immediately before starting flash.
- Device codename validation against ROM codenames (`MIN_CODENAME_PREFIX = 4`, strict block for Xiaomi/others, explicit warning for OPLUS).
- Bootloader/FastbootD mode enforcement (Xiaomi requires Bootloader; OPLUS without fixes requires FastbootD; OPLUS with fixes requires Bootloader).
- Explicit interactive warning before flashing `lk`/`lk2`/`lk_a`/`lk_b` partitions unless `Skip LK` is enabled.
- Two-step confirmation guard before closing the application while a ROM flash is actively running.

### IV. Non-Blocking Concurrency & Lifecycle Hygiene
Long-running ADB/Fastboot commands, device polling, archive extraction, Google Drive multi-connection downloads, Scrcpy, and driver operations MUST run on background `WorkerThread` instances. Workers MUST support cancellation, retired-worker pruning, and deterministic cleanup on window close (including removing temporary `ntflashtool_edl` and `usb_driver` folders).

### V. Single-Source Bilingual i18n & Theme Parity
`core/translator.py` (`en` and `vi`, default `vi`) remains the single source of truth for translations, consumed by both Python worker messages and the React UI. Both Dark mode (default hardware utility) and Light mode (plus OS `System` auto-detection) MUST maintain readable contrast, clear state semantics, and synchronized native Windows titlebar theming.

### VI. Packaging & Build Parity
Every runtime asset (`web/dist`, `logo.ico`, `logo.png`, `logo.svg`, `token.enc`) MUST work identically whether invoked from source (`python app.py`) or packaged via `python build.py` (PyInstaller `--onedir` / `--onefile`).

## Technical Constraints
- Desktop runtime: Python 3.12+ with `pywebview>=6.0.0` (Windows Edge WebView2 / WinForms backend).
- Frontend stack: React 19 + TypeScript + Vite (`base: './'`) + `lucide-react` + self-hosted `@fontsource/be-vietnam-pro` & `@fontsource/jetbrains-mono`.
- Legacy PyQt6 / PyQt6-Fluent-Widgets code in `ui/` is retired and replaced by `bridge/` + `web/`.

## Governance
All code changes MUST trace back to `.specify/specs/001-nt-flash-tools-v2/`. Automated Python unit tests and `tsc --noEmit && vite build` MUST pass before declaring a milestone complete.

**Version**: 2.0.0 | **Ratified**: 2026-12-10 | **Last Amended**: 2026-12-10
