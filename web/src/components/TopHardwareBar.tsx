import React from "react";
import {
  AlertTriangle,
  Check,
  Copy,
  HardDrive,
  Languages,
  Lock,
  Moon,
  Power,
  RefreshCw,
  RotateCcw,
  Sun,
  Terminal,
  Unlock,
  Wrench,
} from "lucide-react";
import { useI18n } from "../i18n/useI18n";
import type {
  DeviceEntry,
  DeviceInfo,
  LanguageCode,
  PageId,
  ToolsStatus,
} from "../types";

interface TopHardwareBarProps {
  devices: DeviceEntry[];
  activeSerial: string | null;
  deviceInfo: DeviceInfo | null;
  tools: ToolsStatus;
  busy: boolean;
  copiedSerial: boolean;
  resolvedDark: boolean;
  language: LanguageCode;
  onSelectDevice: (serial: string) => void;
  onRefreshDevices: () => void;
  onCopySerial: (serial: string) => void;
  onReboot: (target: string) => void;
  onNavigate: (page: PageId) => void;
  onToggleTheme: () => void;
  onToggleLanguage: () => void;
}

export const TopHardwareBar: React.FC<TopHardwareBarProps> = ({
  devices,
  activeSerial,
  deviceInfo,
  tools,
  busy,
  copiedSerial,
  resolvedDark,
  language,
  onSelectDevice,
  onRefreshDevices,
  onCopySerial,
  onReboot,
  onNavigate,
  onToggleTheme,
  onToggleLanguage,
}) => {
  const { tr } = useI18n();
  const activeDevice =
    devices.find((d) => d.serial === activeSerial) || devices[0] || null;
  const connected = activeDevice !== null;

  const displayName =
    deviceInfo?.name && deviceInfo.name !== "N/A"
      ? deviceInfo.name
      : connected
      ? tr("Android device")
      : tr("Device disconnected");

  const codename =
    deviceInfo?.codename && deviceInfo.codename !== "N/A"
      ? deviceInfo.codename
      : "—";

  const lockRaw = (deviceInfo?.bootloader || "").toLowerCase();
  const isUnlocked = lockRaw.startsWith("unlocked");
  const isLocked = lockRaw.startsWith("locked");

  const modeLabel = connected
    ? activeDevice.state.toLowerCase() === "fastbootd"
      ? "FASTBOOTD"
      : activeDevice.mode.toUpperCase()
    : tr("Offline");

  const modeBadgeClass = !connected
    ? "badge-neutral"
    : modeLabel === "FASTBOOTD"
    ? "badge-info"
    : modeLabel === "FASTBOOT"
    ? "badge-accent"
    : "badge-success";

  const rebootTargets = [
    { key: "system", label: tr("System"), icon: RotateCcw },
    { key: "bootloader", label: tr("Bootloader"), icon: Power },
    { key: "recovery", label: tr("Recovery"), icon: Wrench },
    { key: "fastboot", label: tr("Fastbootd"), icon: Terminal },
  ];

  return (
    <header className="topbar">
      <div className="telemetry-strip">
        {!tools.available && (
          <button
            type="button"
            className="badge badge-warning"
            style={{ cursor: "pointer" }}
            onClick={() => onNavigate("settings")}
            title={tr("ADB/Fastboot not configured. Go to Settings to setup.")}
          >
            <AlertTriangle size={12} strokeWidth={2} />
            <span>{tr("ADB missing")}</span>
          </button>
        )}

        <div className={`hardware-pill ${connected ? "connected" : ""}`}>
          <span className={`status-dot ${connected ? "online" : ""}`} />

          {devices.length > 1 ? (
            <select
              aria-label={tr("Switch Device")}
              className="hw-select"
              value={activeDevice?.serial || ""}
              onChange={(e) => onSelectDevice(e.target.value)}
            >
              {devices.map((d) => (
                <option key={d.serial} value={d.serial}>
                  {d.serial} ({d.mode})
                </option>
              ))}
            </select>
          ) : (
            <span className="hw-device-name" title={displayName}>
              {displayName}
            </span>
          )}

          {connected && (
            <>
              <span className="hw-meta mono" title={tr("Codename:")}>
                {codename}
              </span>

              <button
                type="button"
                className="hw-chip-btn mono"
                onClick={() => onCopySerial(activeDevice.serial)}
                title={tr("Copy Serial")}
              >
                <span>{activeDevice.serial}</span>
                {copiedSerial ? (
                  <Check size={11} strokeWidth={2} />
                ) : (
                  <Copy size={11} strokeWidth={1.75} />
                )}
              </button>
            </>
          )}

          <span className={`badge ${modeBadgeClass}`}>{modeLabel}</span>

          {connected && (isUnlocked || isLocked) && (
            <span
              className={`badge ${isUnlocked ? "badge-success" : "badge-warning"}`}
            >
              {isUnlocked ? (
                <Unlock size={11} strokeWidth={2} />
              ) : (
                <Lock size={11} strokeWidth={2} />
              )}
              <span>{isUnlocked ? "Unlocked" : "Locked"}</span>
            </span>
          )}

          {connected && deviceInfo?.slot && deviceInfo.slot !== "N/A" && (
            <span className="badge badge-neutral hw-meta mono">
              <HardDrive size={11} strokeWidth={1.75} />
              <span>{deviceInfo.slot.replace(" (A/B)", "")}</span>
            </span>
          )}
        </div>
      </div>

      <div className="topbar-divider" aria-hidden="true" />

      <div className="reboot-cluster">
        {rebootTargets.map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            type="button"
            className="btn btn-sm"
            disabled={!connected || busy}
            title={tr("Reboot to {0}", label)}
            onClick={() => onReboot(key)}
          >
            <Icon size={13} strokeWidth={1.75} />
            <span className="hw-meta">{label}</span>
          </button>
        ))}

        <button
          type="button"
          className="btn btn-icon"
          aria-label={tr("Refresh Devices")}
          title={tr("Refresh Devices")}
          disabled={busy}
          onClick={onRefreshDevices}
        >
          <RefreshCw size={14} strokeWidth={1.75} />
        </button>

        <button
          type="button"
          className="btn btn-icon"
          aria-label={tr("Theme")}
          title={tr("Theme")}
          onClick={onToggleTheme}
        >
          {resolvedDark ? <Sun size={14} /> : <Moon size={14} />}
        </button>

        <button
          type="button"
          className="btn btn-sm mono"
          aria-label={tr("Language")}
          title={tr("Language")}
          onClick={onToggleLanguage}
        >
          <Languages size={13} />
          <span>{language.toUpperCase()}</span>
        </button>
      </div>
    </header>
  );
};
