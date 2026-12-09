import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Circle,
  Copy,
  Download,
  FileArchive,
  FolderOpen,
  Layers,
  Loader2,
  Play,
  SlidersHorizontal,
  Square,
  Trash2,
  Upload,
  X,
  XCircle,
} from "lucide-react";
import { SwitchToggle } from "../components/SwitchToggle";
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
  const [showPartitions, setShowPartitions] = useState(true);
  const [autoScroll, setAutoScroll] = useState(true);
  const consoleRef = useRef<HTMLDivElement | null>(null);
  const activeStepRef = useRef<HTMLDivElement | null>(null);

  const connected = devices.length > 0 && activeSerial !== null;
  const isBusy = flashState === "running" || romExtractStatus.active;

  useEffect(() => {
    if (autoScroll && consoleRef.current) {
      consoleRef.current.scrollTop = consoleRef.current.scrollHeight;
    }
  }, [logLines, autoScroll]);

  useEffect(() => {
    if (activeStepRef.current) {
      activeStepRef.current.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }, [flashSteps]);

  const partitionAnalysis = useMemo(() => {
    if (!rom) return { selectedCount: 0, skippedSet: new Set<string>() };
    const skipped = new Set<string>();
    let selectedCount = 0;
    for (const img of rom.images) {
      const partLower = img.partition.toLowerCase();
      const skipFw = options.skip_firmware && img.folder_type.toLowerCase() === "firmware";
      const skipPre = options.skip_preloader && PRELOADER_PARTS.has(partLower);
      const skipLk = options.skip_lk && LK_PARTS.has(partLower);
      if (skipFw || skipPre || skipLk) {
        skipped.add(partLower);
      } else {
        selectedCount += 1;
      }
    }
    return { selectedCount, skippedSet: skipped };
  }, [rom, options]);

  const codenameCheck = useMemo(() => {
    if (!rom || !rom.codenames.length || !deviceInfo?.codename || deviceInfo.codename === "N/A") {
      return "unverified";
    }
    const devCode = deviceInfo.codename.toLowerCase();
    return rom.codenames.some((rc) => codenameMatchesClient(devCode, rc))
      ? "match"
      : "mismatch";
  }, [rom, deviceInfo]);

  const isOplus = rom?.brand?.toLowerCase() === "oplus";

  const statusBadge = () => {
    if (romExtractStatus.active) return { cls: "badge-info", text: tr("Extracting") };
    if (flashState === "running") return { cls: "badge-info", text: tr("Flashing") };
    if (flashState === "success") return { cls: "badge-success", text: tr("Done") };
    if (flashState === "error") return { cls: "badge-danger", text: tr("Failed") };
    return { cls: "badge-neutral", text: tr("Idle") };
  };

  const badge = statusBadge();

  const runningIdx = flashSteps.findIndex((s) => s.status === 1);
  const doneCount = flashSteps.filter((s) => s.status === 2).length;

  return (
    <div className="dashboard-root">
      {dropHover && (
        <div className="drop-overlay">
          <Upload size={26} />
          <span>{tr("Drop ROM or Folder here")}</span>
        </div>
      )}

      {/* ── LEFT COLUMN: ROM PACKAGE & OPTIONS ── */}
      <div className="dashboard-col">
        <div className="dashboard-left-scroll">
          <section className="panel">
            <div className="panel-header">
              <div className="panel-title">
                <Layers size={15} strokeWidth={1.75} color="var(--accent)" />
                <span>{tr("Flash Configuration")}</span>
              </div>
              <div className="row-gap">
                {rom && (
                  <span className="badge badge-accent tabular">
                    {tr("{0} partitions", partitionAnalysis.selectedCount)}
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
                className={`dropzone ${
                  rom?.error ? "error" : rom ? "loaded" : ""
                }`}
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
                    <div className="dropzone-sub mono">
                      {romExtractStatus.active
                        ? `${romExtractStatus.progress}%`
                        : rom?.error
                        ? rom.error
                        : rom
                        ? rom.rom_dir
                        : tr(
                            "Click to pick file, or drag & drop .install / .zip / .7z / folder"
                          )}
                    </div>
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

              {romExtractStatus.active && (
                <div className="progress-track" style={{ marginTop: 10 }}>
                  <div
                    className="progress-fill"
                    style={{ width: `${romExtractStatus.progress}%` }}
                  />
                </div>
              )}
            </div>

            {rom && (
              <div className="panel-section">
                <div
                  className="row-gap"
                  style={{ justifyContent: "space-between", marginBottom: 6 }}
                >
                  <div className="row-gap">
                    <span className="badge badge-neutral mono">
                      {rom.brand.toUpperCase()}
                    </span>
                    {codenameCheck === "match" && (
                      <span className="badge badge-success">
                        {tr("Codename Match")}
                      </span>
                    )}
                    {codenameCheck === "mismatch" && (
                      <span className="badge badge-danger">
                        {tr("Codename Mismatch")}
                      </span>
                    )}
                    {codenameCheck === "unverified" && (
                      <span className="badge badge-neutral">
                        {tr("Codename Unverified")}
                      </span>
                    )}
                  </div>
                  <span className="hw-meta tabular mono">
                    {tr("Total Size")}: {formatBytes(rom.total_size_bytes)}
                  </span>
                </div>

                {rom.metadata.length > 0 && (
                  <div className="rom-meta-grid">
                    {rom.metadata.flatMap((sec) =>
                      sec.items.map((item, i) => (
                        <div key={`${sec.section}-${item.key}-${i}`} className="rom-meta-item">
                          <span className="rom-meta-key">{tr(item.key)}</span>
                          <span className="rom-meta-val" title={item.value}>
                            {item.value}
                          </span>
                        </div>
                      ))
                    )}
                  </div>
                )}

                <div
                  className="row-gap"
                  style={{ justifyContent: "space-between", marginTop: 10 }}
                >
                  <button
                    type="button"
                    className="btn btn-sm btn-ghost"
                    style={{ padding: "0 4px" }}
                    onClick={() => setShowPartitions((v) => !v)}
                  >
                    {showPartitions ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                    <span>
                      {tr("Partition Queue")} ({partitionAnalysis.selectedCount}/
                      {rom.images.length})
                    </span>
                  </button>
                </div>

                {showPartitions && rom.images.length > 0 && (
                  <div className="partition-table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>{tr("Partition")}</th>
                          <th>{tr("Folder")}</th>
                          <th style={{ textAlign: "right" }}>{tr("Size")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rom.images.map((img) => {
                          const isSkipped = partitionAnalysis.skippedSet.has(
                            img.partition.toLowerCase()
                          );
                          return (
                            <tr
                              key={`${img.folder_type}-${img.partition}`}
                              className={isSkipped ? "row-skipped" : ""}
                            >
                              <td className="mono">{img.partition}</td>
                              <td style={{ color: "var(--text-secondary)" }}>
                                {img.folder_type}
                              </td>
                              <td
                                className="mono tabular"
                                style={{ textAlign: "right", color: "var(--text-secondary)" }}
                              >
                                {formatBytes(img.size_bytes)}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}

            <div className="panel-section">
              <div
                className="panel-title"
                style={{ marginBottom: 10, fontSize: 12.5, color: "var(--text-secondary)" }}
              >
                <SlidersHorizontal size={14} />
                <span>{tr("Flash options")}</span>
              </div>

              <div className="options-grid">
                <SwitchToggle
                  label={tr("Wipe Data (Clean Flash)")}
                  checked={options.wipe_data}
                  disabled={isBusy}
                  dangerWhenOn
                  onChange={(v) =>
                    onChangeOptions({
                      ...options,
                      wipe_data: v,
                      erase_frp: v ? options.erase_frp : false,
                    })
                  }
                />

                <SwitchToggle
                  label={tr("Erase FRP")}
                  hint={tr("Requires Wipe Data enabled. Erases Factory Reset Protection.")}
                  checked={options.erase_frp}
                  disabled={isBusy || !options.wipe_data}
                  onChange={(v) => onChangeOptions({ ...options, erase_frp: v })}
                />

                <SwitchToggle
                  label={tr("Skip Firmware")}
                  hint={tr("Skip all images from the firmware directory.")}
                  checked={options.skip_firmware}
                  disabled={isBusy}
                  onChange={(v) => onChangeOptions({ ...options, skip_firmware: v })}
                />

                <SwitchToggle
                  label={tr("Skip LK")}
                  hint={tr("Skip flashing LK (Little Kernel) partitions to avoid bricking.")}
                  checked={options.skip_lk}
                  disabled={isBusy}
                  onChange={(v) => onChangeOptions({ ...options, skip_lk: v })}
                />

                <SwitchToggle
                  label={tr("Auto Reboot")}
                  hint={tr("Reboot to system automatically after flashing.")}
                  checked={options.auto_reboot}
                  disabled={isBusy}
                  onChange={(v) => onChangeOptions({ ...options, auto_reboot: v })}
                />

                <SwitchToggle
                  label={tr("Skip Preloader")}
                  hint={tr("Skip flashing preloader partitions (preloader / preloader_raw).")}
                  checked={options.skip_preloader}
                  disabled={isBusy}
                  onChange={(v) => onChangeOptions({ ...options, skip_preloader: v })}
                />

                {isOplus && (
                  <>
                    <SwitchToggle
                      label={tr("Fix FastbootD")}
                      checked={options.fix_fastbootd}
                      disabled={isBusy}
                      onChange={(v) => onChangeOptions({ ...options, fix_fastbootd: v })}
                    />
                    <SwitchToggle
                      label={tr("Fix Fake Lock State")}
                      checked={options.fix_fake_lock}
                      disabled={isBusy}
                      onChange={(v) => onChangeOptions({ ...options, fix_fake_lock: v })}
                    />
                  </>
                )}
              </div>
            </div>
          </section>
        </div>

        <div className="action-footer">
          <button
            type="button"
            className="btn btn-lg"
            disabled={flashState !== "running"}
            onClick={onCancelFlash}
          >
            <Square size={14} />
            <span>{tr("Cancel")}</span>
          </button>

          <button
            type="button"
            className="btn btn-primary btn-lg"
            style={{ flex: 1 }}
            disabled={!connected || isBusy || !rom || partitionAnalysis.selectedCount === 0}
            onClick={onStartFlash}
          >
            <Play size={15} />
            <span>
              {rom && partitionAnalysis.selectedCount > 0
                ? tr("Flash {0} partitions", partitionAnalysis.selectedCount)
                : tr("Start Flash ROM")}
            </span>
          </button>
        </div>
      </div>

      {/* ── RIGHT COLUMN: PIPELINE & LIVE LOG CONSOLE ── */}
      <div className="dashboard-col">
        <section className="panel" style={{ flex: "0 0 auto" }}>
          <div className="panel-header">
            <div className="panel-title">
              <Activity size={15} strokeWidth={1.75} color="var(--accent)" />
              <span>{tr("Flash Process")}</span>
            </div>
            <div className="row-gap">
              {(flashState === "running" || elapsedSec > 0) && (
                <span className="hw-meta mono tabular">
                  {tr("Elapsed")}: {formatDuration(elapsedSec)}
                </span>
              )}
              <span className={`badge ${badge.cls}`}>{badge.text}</span>
            </div>
          </div>

          <div className="panel-body">
            <div
              className="row-gap"
              style={{ justifyContent: "space-between", marginBottom: 7 }}
            >
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ fontWeight: 600, fontSize: 13 }}>
                  {currentStepLabel || tr("Waiting to start")}
                </div>
                {sparseInfo && (
                  <div className="mono tabular" style={{ fontSize: 11.5, color: "var(--info)" }}>
                    {sparseInfo}
                  </div>
                )}
              </div>
              <div className="mono tabular" style={{ fontWeight: 700, fontSize: 15 }}>
                {flashProgress}%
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

            <div className="checklist-scroll">
              {flashSteps.length === 0 ? (
                <div style={{ fontSize: 12, color: "var(--text-muted)", padding: "6px 2px" }}>
                  {tr("Flash steps will appear here.")}
                </div>
              ) : (
                flashSteps.map((step, idx) => {
                  const cls =
                    step.status === 1
                      ? "running"
                      : step.status === 2
                      ? "success"
                      : step.status === 3
                      ? "failed"
                      : "";
                  return (
                    <div
                      key={`${idx}-${step.label}`}
                      ref={idx === runningIdx ? activeStepRef : undefined}
                      className={`step-row ${cls}`}
                    >
                      {step.status === 1 ? (
                        <Loader2 size={13} className="spin" />
                      ) : step.status === 2 ? (
                        <CheckCircle2 size={13} />
                      ) : step.status === 3 ? (
                        <XCircle size={13} />
                      ) : (
                        <Circle size={12} />
                      )}
                      <span className="mono tabular" style={{ minWidth: 26, fontSize: 11 }}>
                        {String(idx + 1).padStart(2, "0")}
                      </span>
                      <span style={{ flex: 1 }}>{step.label}</span>
                    </div>
                  );
                })
              )}
            </div>

            {flashSteps.length > 0 && (
              <div
                className="hw-meta mono tabular"
                style={{ marginTop: 6, textAlign: "right" }}
              >
                {doneCount}/{flashSteps.length}
              </div>
            )}
          </div>
        </section>

        <section className="panel" style={{ flex: 1 }}>
          <div className="panel-header">
            <div className="panel-title">
              <span>{tr("Log")}</span>
            </div>
            <div className="row-gap">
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

          <div className="panel-body" style={{ flex: 1, display: "flex", minHeight: 0 }}>
            <div ref={consoleRef} className="console-box">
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
                  } else if (trimmed.startsWith("⚠") || trimmed.startsWith("⏳") || trimmed.startsWith("⏭")) {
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
          </div>
        </section>
      </div>
    </div>
  );
};
