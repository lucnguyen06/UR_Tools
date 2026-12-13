import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowUpCircle,
  Copy,
  Download,
  FileArchive,
  FolderOpen,
  Layers,
  Square,
  Terminal,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { useI18n } from "../i18n/useI18n";
import type {
  DeviceEntry,
  DeviceInfo,
  FlashOptions,
  FlashStep,
  FlashVisualState,
  RomPackage,
} from "../types";

interface DashboardPageProps {
  devices: DeviceEntry[];
  activeSerial: string | null;
  deviceInfo: DeviceInfo | null;
  rom: RomPackage | null;
  romExtractStatus: { active: boolean; progress: number; text: string };
  options: FlashOptions;
  onChangeOptions: (next: FlashOptions) => void;
  flashState: FlashVisualState;
  flashProgress: number;
  flashSteps: FlashStep[];
  currentStepLabel: string;
  sparseInfo: string;
  elapsedSec: number;
  logLines: string[];
  onPickRomFile: () => void;
  onPickRomFolder: () => void;
  onClearRom: () => void;
  onStartFlash: () => void;
  onCancelFlash: () => void;
  onCopyLog: () => void;
  onClearLog: () => void;
  onExportLog: () => void;
  dropHover: boolean;
}

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "—";
  const units = ["B", "KB", "MB", "GB"];
  let val = bytes;
  for (const unit of units) {
    if (val < 1024 || unit === "GB") {
      return unit === "B" ? `${Math.round(val)} ${unit}` : `${val.toFixed(1)} ${unit}`;
    }
    val /= 1024;
  }
  return "—";
}

function formatDuration(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function codenameMatchesClient(deviceCode: string, romCode: string): boolean {
  const d = (deviceCode || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  const r = (romCode || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  if (!d || !r) return true;
  if (d === r) return true;
  const [shorter, longer] = d.length <= r.length ? [d, r] : [r, d];
  return shorter.length >= 4 && longer.startsWith(shorter);
}

const PRELOADER_PARTS = new Set([
  "preloader",
  "preloader_raw",
  "preloader_a",
  "preloader_b",
  "preloader1",
  "preloader2",
]);

const LK_PARTS = new Set(["lk", "lk2", "lk_a", "lk_b"]);

const MODEM_PARTS = new Set([
  "modem",
  "modem_a",
  "modem_b",
  "modemfirmware",
  "modemfirmware_a",
  "modemfirmware_b",
]);

export const DashboardPage: React.FC<DashboardPageProps> = ({
  devices,
  activeSerial,
  deviceInfo,
  rom,
  romExtractStatus,
  options,
  onChangeOptions,
  flashState,
  flashProgress,
  flashSteps,
  currentStepLabel,
  sparseInfo,
  elapsedSec,
  logLines,
  onPickRomFile,
  onPickRomFolder,
  onClearRom,
  onStartFlash,
  onCancelFlash,
  onCopyLog,
  onClearLog,
  onExportLog,
  dropHover,
}) => {
  const { tr } = useI18n();
  const [autoScroll, setAutoScroll] = useState(true);
  const consoleRef = useRef<HTMLDivElement | null>(null);

  const connected = devices.length > 0 && activeSerial !== null;
  const isBusy = flashState === "running" || romExtractStatus.active;
  const isOplus = rom?.brand?.toLowerCase() === "oplus";

  useEffect(() => {
    if (autoScroll && consoleRef.current) {
      consoleRef.current.scrollTop = consoleRef.current.scrollHeight;
    }
  }, [logLines, autoScroll]);

  const selectedPartitionCount = useMemo(() => {
    if (!rom) return 0;
    let selectedCount = 0;
    for (const img of rom.images) {
      const partLower = img.partition.toLowerCase();
      const skipFw =
        options.skip_firmware && img.folder_type.toLowerCase() === "firmware";
      const skipPre = options.skip_preloader && PRELOADER_PARTS.has(partLower);
      const skipLk = options.skip_lk && LK_PARTS.has(partLower);
      const skipModem = options.skip_modem && MODEM_PARTS.has(partLower);
      if (!skipFw && !skipPre && !skipLk && !skipModem) {
        selectedCount += 1;
      }
    }
    return selectedCount;
  }, [rom, options]);

  const codenameCheck = useMemo(() => {
    if (
      !rom ||
      !rom.codenames.length ||
      !deviceInfo?.codename ||
      deviceInfo.codename === "N/A"
    ) {
      return "unverified";
    }
    const devCode = deviceInfo.codename.toLowerCase();
    return rom.codenames.some((rc) => codenameMatchesClient(devCode, rc))
      ? "match"
      : "mismatch";
  }, [rom, deviceInfo]);

  const completedSteps = useMemo(
    () => flashSteps.filter((s) => s.status === 2).length,
    [flashSteps]
  );

  return (
    <div className="flash-workbench">
      {dropHover && (
        <div className="drop-overlay">
          <Upload size={26} />
          <span>{tr("Drop ROM or Folder here")}</span>
        </div>
      )}

      {/* ── TWO-COLUMN WORKBENCH: FLASH CONFIG + OPTIONS | EXECUTION LOGS ── */}
      <div className="workbench-columns">
        {/* LEFT COLUMN: FLASH CONFIGURATION + SEGMENTED CLEAN/KEEP + GROUPED OPTIONS + ACTIONS */}
        <div className="workbench-left-col">
          <div className="workbench-left">
            <section className="panel">
              <div className="panel-header">
                <div className="panel-title">
                  <Layers size={15} strokeWidth={1.75} color="var(--accent)" />
                  <span>{tr("Flash Configuration")}</span>
                </div>
                <div className="row-gap">
                  {rom && (
                    <span className="badge badge-accent tabular">
                      {tr("{0} partitions", selectedPartitionCount)}
                    </span>
                  )}
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={isBusy}
                  onClick={onPickRomFolder}
                >
                  <FolderOpen size={13} />
                  <span>{tr("Select Folder")}</span>
                </button>
              </div>
            </div>

            <div className="panel-body">
              <div
                role="button"
                tabIndex={0}
                className={`dropzone ${rom?.error ? "error" : rom ? "loaded" : ""}`}
                onClick={() => !isBusy && onPickRomFile()}
                onKeyDown={(e) => {
                  if ((e.key === "Enter" || e.key === " ") && !isBusy) {
                    e.preventDefault();
                    onPickRomFile();
                  }
                }}
              >
                <div className="dropzone-main">
                  <div className="dropzone-icon">
                    <FileArchive size={17} strokeWidth={1.75} />
                  </div>
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div className="dropzone-title">
                      {romExtractStatus.active
                        ? romExtractStatus.text
                        : rom
                        ? rom.source_path.split(/[\\/]/).pop()
                        : tr("Select ROM config file")}
                    </div>
                    {romExtractStatus.active ? (
                      <div className="progress-track" style={{ marginTop: 6 }}>
                        <div
                          className="progress-fill"
                          style={{ width: `${romExtractStatus.progress}%` }}
                        />
                      </div>
                    ) : rom?.error ? (
                      <div className="dropzone-sub" style={{ color: "var(--danger)" }}>
                        {rom.error}
                      </div>
                    ) : rom ? (
                      <div className="dropzone-sub mono" title={rom.rom_dir}>
                        {rom.rom_dir}
                      </div>
                    ) : (
                      <div className="dropzone-sub mono">
                        {tr("Click to pick file, or drag & drop .install / .zip / .7z / folder")}
                      </div>
                    )}
                  </div>
                </div>

                {rom && !isBusy && (
                  <button
                    type="button"
                    className="btn btn-icon btn-ghost"
                    title={tr("Clear ROM")}
                    aria-label={tr("Clear ROM")}
                    onClick={(e) => {
                      e.stopPropagation();
                      onClearRom();
                    }}
                  >
                    <X size={14} />
                  </button>
                )}
              </div>
            </div>

            {rom && (
              <div className="panel-section">
                <div
                  className="row-gap"
                  style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}
                >
                  <div className="row-gap">
                    <span className="badge badge-neutral mono">
                      {rom.brand.toUpperCase()}
                    </span>
                    {codenameCheck === "match" ? (
                      <span className="badge badge-success">
                        {tr("Codename Match")}
                      </span>
                    ) : codenameCheck === "mismatch" ? (
                      <span className="badge badge-danger">
                        {tr("Codename Mismatch")}
                      </span>
                    ) : (
                      <span className="badge badge-neutral">
                        {tr("Codename Unverified")}
                      </span>
                    )}
                  </div>
                  <span className="hw-meta">
                    {tr("Total Size")}:{" "}
                    <strong
                      className="mono tabular"
                      style={{ color: "var(--text-primary)", fontWeight: 600 }}
                    >
                      {formatBytes(rom.total_size_bytes)}
                    </strong>
                  </span>
                </div>

                {rom.metadata.length > 0 && (
                  <div className="rom-meta-grid">
                    {rom.metadata.flatMap((sec) =>
                      sec.items.map((item, idx) => (
                        <div
                          key={`${sec.section}-${item.key}-${idx}`}
                          className="rom-meta-item"
                        >
                          <span className="rom-meta-key">{item.label || item.key}</span>
                          <span className="rom-meta-val" title={item.value}>
                            {item.value}
                          </span>
                        </div>
                      ))
                    )}
                  </div>
                )}
              </div>
            )}
          </section>

          <section className="panel">
            <div className="panel-body" style={{ padding: 12 }}>
              <div className="segmented-bar" role="tablist">
                <button
                  type="button"
                  role="tab"
                  aria-selected={options.wipe_data}
                  disabled={isBusy}
                  className={`segmented-btn ${options.wipe_data ? "active" : ""}`}
                  onClick={() => {
                    if (!options.wipe_data) {
                      onChangeOptions({ ...options, wipe_data: true, erase_frp: true });
                    }
                  }}
                >
                  {tr("Clean Flash (Format Data)")}
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={!options.wipe_data}
                  disabled={isBusy}
                  className={`segmented-btn ${!options.wipe_data ? "active" : ""}`}
                  onClick={() =>
                    onChangeOptions({
                      ...options,
                      wipe_data: false,
                      erase_frp: false,
                    })
                  }
                >
                  {tr("Keep Data")}
                </button>
              </div>

              <div className={`mode-note ${options.wipe_data ? "danger" : ""}`}>
                {options.wipe_data ? (
                  <>
                    <code className="code-pill">fastboot -w</code> —{" "}
                    {tr("Runs fastboot -w to wipe userdata and metadata cleanly.")}
                  </>
                ) : (
                  tr("Preserves existing user data (dirty flash / OTA update).")
                )}
              </div>
            </div>
          </section>

          <section className="panel">
            <div className="opt-row">
              <div className="opt-row-info">
                <div className="opt-row-title">{tr("After flashing completes")}</div>
                <div className="opt-row-sub">
                  {tr("Action after all partitions succeed")}
                </div>
              </div>
              <select
                aria-label={tr("After flashing completes")}
                className="select"
                disabled={isBusy}
                value={options.auto_reboot ? "reboot" : "stay"}
                onChange={(e) =>
                  onChangeOptions({
                    ...options,
                    auto_reboot: e.target.value === "reboot",
                  })
                }
              >
                <option value="reboot">{tr("Auto Reboot to System")}</option>
                <option value="stay">{tr("Stay in Fastboot")}</option>
              </select>
            </div>

            <div className="opt-row">
              <div className="opt-row-info">
                <div className="opt-row-title">{tr("Skip Firmware Flash")}</div>
                <div className="opt-row-sub">
                  {tr("Flash only system images, keeping current firmware & baseband.")}
                </div>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={options.skip_firmware}
                aria-label={tr("Skip Firmware Flash")}
                disabled={isBusy}
                onClick={() =>
                  onChangeOptions({
                    ...options,
                    skip_firmware: !options.skip_firmware,
                  })
                }
                className={`switch-track ${options.skip_firmware ? "checked" : ""}`}
              >
                <span className="switch-thumb" />
              </button>
            </div>

            <div className="opt-row">
              <div className="opt-row-info">
                <div className="opt-row-title">
                  {tr("Skip LK")} (<code className="code-pill">lk.img</code>)
                </div>
                <div className="opt-row-sub">
                  {tr("Skip flashing LK (Little Kernel) partitions to avoid bricking.")}
                </div>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={options.skip_lk}
                aria-label={tr("Skip LK")}
                disabled={isBusy}
                onClick={() =>
                  onChangeOptions({ ...options, skip_lk: !options.skip_lk })
                }
                className={`switch-track ${options.skip_lk ? "checked" : ""}`}
              >
                <span className="switch-thumb" />
              </button>
            </div>

            <div className="opt-row">
              <div className="opt-row-info">
                <div className="opt-row-title">
                  {tr("Skip Preloader")} (<code className="code-pill">preloader</code>)
                </div>
                <div className="opt-row-sub">
                  {tr("Skip flashing preloader partitions (preloader / preloader_raw).")}
                </div>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={options.skip_preloader}
                aria-label={tr("Skip Preloader")}
                disabled={isBusy}
                onClick={() =>
                  onChangeOptions({
                    ...options,
                    skip_preloader: !options.skip_preloader,
                  })
                }
                className={`switch-track ${options.skip_preloader ? "checked" : ""}`}
              >
                <span className="switch-thumb" />
              </button>
            </div>

            <div className="opt-row">
              <div className="opt-row-info">
                <div className="opt-row-title">
                  {tr("Skip Modem")} (<code className="code-pill">modem</code> /{" "}
                  <code className="code-pill">modemfirmware</code>)
                </div>
                <div className="opt-row-sub">
                  {tr("Skip flashing modem partitions (modem / modemfirmware).")}
                </div>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={options.skip_modem}
                aria-label={tr("Skip Modem")}
                disabled={isBusy}
                onClick={() =>
                  onChangeOptions({
                    ...options,
                    skip_modem: !options.skip_modem,
                  })
                }
                className={`switch-track ${options.skip_modem ? "checked" : ""}`}
              >
                <span className="switch-thumb" />
              </button>
            </div>

            <div className={`opt-row ${!options.wipe_data ? "disabled" : ""}`}>
              <div className="opt-row-info">
                <div className="opt-row-title">
                  {tr("Erase FRP")} (<code className="code-pill">frp</code>)
                </div>
                <div className="opt-row-sub">
                  {tr("Requires Wipe Data enabled. Erases Factory Reset Protection.")}
                </div>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={options.erase_frp}
                aria-label={tr("Erase FRP")}
                disabled={isBusy || !options.wipe_data}
                onClick={() =>
                  onChangeOptions({ ...options, erase_frp: !options.erase_frp })
                }
                className={`switch-track ${options.erase_frp ? "checked" : ""}`}
              >
                <span className="switch-thumb" />
              </button>
            </div>

            {isOplus && (
              <>
                <div className="opt-row">
                  <div className="opt-row-info">
                    <div className="opt-row-title">{tr("Fix FastbootD")}</div>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={options.fix_fastbootd}
                    aria-label={tr("Fix FastbootD")}
                    disabled={isBusy}
                    onClick={() =>
                      onChangeOptions({
                        ...options,
                        fix_fastbootd: !options.fix_fastbootd,
                      })
                    }
                    className={`switch-track ${options.fix_fastbootd ? "checked" : ""}`}
                  >
                    <span className="switch-thumb" />
                  </button>
                </div>

                <div className="opt-row">
                  <div className="opt-row-info">
                    <div className="opt-row-title">{tr("Fix Fake Lock State")}</div>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={options.fix_fake_lock}
                    aria-label={tr("Fix Fake Lock State")}
                    disabled={isBusy}
                    onClick={() =>
                      onChangeOptions({
                        ...options,
                        fix_fake_lock: !options.fix_fake_lock,
                      })
                    }
                    className={`switch-track ${options.fix_fake_lock ? "checked" : ""}`}
                  >
                    <span className="switch-thumb" />
                  </button>
                </div>
              </>
            )}
          </section>
          </div>

          <div className="workbench-actions">
            <button
              type="button"
              className="btn btn-pill"
              disabled={flashState !== "running"}
              onClick={onCancelFlash}
            >
              <Square size={13} />
              <span>{tr("Cancel")}</span>
            </button>

            <button
              type="button"
              className="btn btn-primary btn-pill"
              style={{ padding: "0 20px" }}
              disabled={
                !connected ||
                isBusy ||
                !rom ||
                selectedPartitionCount === 0
              }
              onClick={onStartFlash}
            >
              <ArrowUpCircle size={16} strokeWidth={2} />
              <span>{tr("Start Flash ROM")}</span>
            </button>
          </div>
        </div>

        {/* RIGHT COLUMN: FULL-HEIGHT EXECUTION LOGS */}
        <section className="panel workbench-right">
          <div className="panel-header">
            <div className="panel-title">
              <Terminal size={14} strokeWidth={1.75} color="var(--accent)" />
              <span>{tr("Execution Logs")}</span>
              <span className="badge badge-neutral tabular">{logLines.length}</span>
            </div>

            <div className="row-gap" style={{ flexShrink: 0 }}>
              <button
                type="button"
                className={`btn btn-sm ${autoScroll ? "btn-active-toggle" : ""}`}
                onClick={() => setAutoScroll((v) => !v)}
              >
                <span>{tr("Auto-scroll")}</span>
              </button>
              <button
                type="button"
                className="btn btn-icon"
                title={tr("Copy Log")}
                aria-label={tr("Copy Log")}
                onClick={onCopyLog}
              >
                <Copy size={13} />
              </button>
              <button
                type="button"
                className="btn btn-icon"
                title={tr("Clear Log")}
                aria-label={tr("Clear Log")}
                onClick={onClearLog}
              >
                <Trash2 size={13} />
              </button>
              <button
                type="button"
                className="btn btn-icon"
                title={tr("Export Log")}
                aria-label={tr("Export Log")}
                onClick={onExportLog}
              >
                <Download size={13} />
              </button>
            </div>
          </div>

          {(flashState !== "idle" || flashProgress > 0) && (
            <div
              className="panel-section"
              style={{ borderTop: "none", borderBottom: "1px solid var(--border)" }}
            >
              <div
                className="row-gap"
                style={{ justifyContent: "space-between", marginBottom: 6 }}
              >
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div style={{ fontWeight: 600, fontSize: 12.5 }}>
                    {currentStepLabel || tr("Waiting to start")}
                  </div>
                  {sparseInfo && (
                    <div
                      className="mono tabular"
                      style={{ fontSize: 11, color: "var(--info)" }}
                    >
                      {sparseInfo}
                    </div>
                  )}
                </div>
                <div className="row-gap" style={{ flexShrink: 0 }}>
                  {flashSteps.length > 0 && (
                    <span className="hw-meta mono tabular">
                      {completedSteps}/{flashSteps.length}
                    </span>
                  )}
                  {elapsedSec > 0 && (
                    <span className="hw-meta mono tabular">
                      {formatDuration(elapsedSec)}
                    </span>
                  )}
                  <span className="mono tabular" style={{ fontWeight: 700 }}>
                    {flashProgress}%
                  </span>
                </div>
              </div>
              <div className="progress-track">
                <div
                  className={`progress-fill ${
                    flashState === "success"
                      ? "success"
                      : flashState === "error"
                      ? "error"
                      : ""
                  }`}
                  style={{ width: `${flashProgress}%` }}
                />
              </div>
            </div>
          )}

          <div ref={consoleRef} className="console-box logs-panel-console">
            {logLines.length === 0 ? (
              <span style={{ color: "var(--text-muted)" }}>
                {tr("Waiting to start")}...
              </span>
            ) : (
              logLines.map((line, i) => {
                const trimmed = line.trim();
                let cls = "";
                if (trimmed.startsWith("──") || trimmed.startsWith("===")) {
                  cls = "log-line-step";
                } else if (trimmed.startsWith("✔") || trimmed.startsWith("🔓")) {
                  cls = "log-line-ok";
                } else if (trimmed.startsWith("✖")) {
                  cls = "log-line-err";
                } else if (
                  trimmed.startsWith("⚠") ||
                  trimmed.startsWith("⏳") ||
                  trimmed.startsWith("⏭")
                ) {
                  cls = "log-line-warn";
                }
                return (
                  <div key={i} className={cls}>
                    {line || "\u00A0"}
                  </div>
                );
              })
            )}
          </div>
        </section>
      </div>
    </div>
  );
};
