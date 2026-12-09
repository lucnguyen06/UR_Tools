---
name: UR Tools
description: Pro Hardware / Dev Utility workbench for Android ROM flashing and ADB/Fastboot diagnostics.
colors:
  accent-signal: "#2f81f7"
  accent-hover: "#4692ff"
  ground-obsidian: "#000000"
  shell-graphite: "#000000"
  panel-slate: "#050608"
  surface-raised: "#0c0e13"
  hairline-steel: "#1a1e26"
  hairline-strong: "#2a3140"
  ink-primary: "#f5f7fa"
  ink-secondary: "#9ca6b8"
  ink-muted: "#6d778a"
  status-success: "#22c57b"
  status-info: "#38bdf8"
  status-warning: "#f59e0b"
  status-danger: "#f05252"
  console-void: "#000000"
typography:
  title:
    fontFamily: "Be Vietnam Pro, system-ui, sans-serif"
    fontSize: "18px"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "-0.02em"
  body:
    fontFamily: "Be Vietnam Pro, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.45
  mono:
    fontFamily: "JetBrains Mono, Cascadia Code, Consolas, monospace"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.55
rounded:
  sm: "6px"
  md: "8px"
  lg: "10px"
spacing:
  sm: "8px"
  md: "14px"
  lg: "22px"
components:
  button-primary:
    backgroundColor: "{colors.accent-signal}"
    textColor: "#ffffff"
    rounded: "{rounded.md}"
    padding: "0 16px"
    height: "38px"
  panel-surface:
    backgroundColor: "{colors.panel-slate}"
    textColor: "{colors.ink-primary}"
    rounded: "{rounded.lg}"
    padding: "14px"
---

# Design System: UR Tools

## Overview

**Creative North Star: "Precision Bench Instrument"**

UR Tools adopts a restrained, high-clarity Pro Hardware / Dev Utility visual language built for long repair-bench sessions. Surfaces stay flat, bordered with crisp 1px hairlines, and avoid glass blur or decorative shadows so hardware telemetry, partition lists, and live streaming flash logs command immediate attention.

**Key Characteristics:**
- Dark-first hardware palette (`#000000` AMOLED ground, `#050608` panel) with full Light mode (`#F3F5F8` ground, `#FFFFFF` panel) parity.
- Persistent Top Hardware Telemetry Bar keeping device status, codename, serial, lock state, and Quick Reboots anchored across every view.
- Self-hosted Vietnamese-native sans (`Be Vietnam Pro`) paired with `JetBrains Mono` strictly for technical identifiers, serials, partition names, file paths, and log streams.

## Colors

Restrained neutral surfaces separated by 1px borders, with saturated hues reserved strictly for primary actions and hardware state.

### Primary
- **Signal Blue** (`#2f81f7` dark / `#1a6ce8` light): Primary action buttons, active navigation border/icon, focus rings, and indeterminate/active progress fill.

### Semantic State
- **Hardware Emerald** (`#22c57b`): Connected USB status dot, ADB mode pill, unlocked bootloader, completed flash steps.
- **Telemetry Cyan** (`#38bdf8`): FastbootD mode pill, sparse chunk progress readout, active flash step highlight.
- **Safety Amber** (`#f59e0b`): Locked bootloader warning, missing Platform Tools alert, optional skip notices.
- **Destructive Crimson** (`#f05252`): Wipe Data (Clean Flash) armed state, failed step highlight, Stop/Abort actions.

### Neutral (Dark AMOLED Default)
- **Pure AMOLED Ground & Shell** (`#000000`): Application backdrop, topbar, sidebar rail, and console log surfaces.
- **Deep Slate Panel** (`#050608`): Primary workbench panels and modals.
- **Raised Control** (`#0c0e13`): Buttons, switches, inputs, chips.
- **Hairline Border** (`#1a1e26` / `#2a3140`): Structural dividers and panel strokes.

## Typography

**Body & UI Font:** `Be Vietnam Pro`, system-ui, sans-serif
**Technical / Telemetry Font:** `JetBrains Mono`, Cascadia Code, Consolas, monospace

### Hierarchy
- **Page Title** (`700`, `18px`, `-0.02em`): Top-of-page view heading.
- **Panel Title** (`600`, `13px`): Section header paired with a 15px Lucide icon.
- **Body / Controls** (`400`/`500`, `12.5px`–`13px`): Switches, descriptions, buttons.
- **Technical Data / Logs** (`JetBrains Mono`, `11.5px`–`12px`, `tabular-nums`): Serials, codenames, partition tables, byte sizes, download speeds, terminal/flash logs.

## Layout

Desktop-first CSS Grid shell (`52px` top telemetry bar + `216px` sidebar rail + fluid main viewport). Below `1060px`, the sidebar collapses to a `62px` icon rail and the Dashboard stacks from 2 columns (`minmax(410px, 1.12fr) minmax(380px, 1fr)`) into a single scrollable column.

## Elevation & Depth

**The Flat-By-Default Rule.** Workbench panels use tonal separation (`#000000` -> `#050608` -> `#0c0e13`) and 1px hairline borders rather than drop shadows. Only floating modals and toast notifications carry `--shadow-popover`.

## Shapes

Consistent compact geometry: `6px` small chips/steps, `8px` buttons/inputs/switches/modals, `10px` structural panels and dropzones, `999px` status pills and switch tracks.

## Components

- **TopHardwareBar**: Persistent 52px header hosting device selector/name, codename, click-to-copy serial, mode/bootloader/slot pills, Quick Reboot cluster, and USB refresh.
- **Panels & Tables**: Flat 1px bordered containers subdivided by internal 1px `.panel-section` hairlines instead of nested cards.
- **Switches**: Custom accessible `role="switch"` rows with explicit `dangerWhenOn` treatment for `Wipe Data (Clean Flash)`.
- **Consoles**: Dedicated `#000000` AMOLED monospace stream viewer with semantic line tinting and custom thin scrollbars.

## Do's and Don'ts

### Do:
- **Do** use `tabular-nums` on every percentage, byte size, speed, elapsed timer, and step index.
- **Do** use `lucide-react` (`strokeWidth={1.75}`) for all UI icons.

### Don't:
- **Don't** place eyebrow/kicker labels above headings.
- **Don't** nest cards inside cards or add one-sided colored vertical accent bars on rounded containers.
- **Don't** use monospace fonts for prose labels or non-technical headings.
