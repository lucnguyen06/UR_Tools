import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, AlertTriangle, CheckCircle2, Info } from "lucide-react";
import { bridge, onBridgeEvent, waitForBridge } from "./bridge/client";
import {
  ConfirmModal,
  DropActionModal,
  LogsModal,
  OtpModal,
  type ConfirmDialogState,
} from "./components/Modals";
import { Sidebar } from "./components/Sidebar";
import { TopHardwareBar } from "./components/TopHardwareBar";
import { I18nProvider, useI18n } from "./i18n/useI18n";
import { DashboardPage } from "./pages/DashboardPage";
import { DriversPage } from "./pages/DriversPage";
import { RomLibraryPage } from "./pages/RomLibraryPage";
import { ScrcpyPage } from "./pages/ScrcpyPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TerminalPage } from "./pages/TerminalPage";
import type {
  DeviceEntry,
  DeviceInfo,
  DroppedFileInfo,
  FlashOptions,
  FlashStep,
  FlashVisualState,
  LanguageCode,
  PageId,
  RomLibEntry,
  RomPackage,
  ThemeMode,
  ToastItem,
  ToolsStatus,
} from "./types";

const DEFAULT_OPTIONS: FlashOptions = {
  wipe_data: true,
  erase_frp: true,
  skip_firmware: false,
  skip_lk: false,
  skip_preloader: false,
  skip_modem: false,
  auto_reboot: true,
  fix_fake_lock: false,
  fix_fastbootd: false,
};

function resolveDarkMode(theme: ThemeMode): boolean {
  if (theme === "Light") return false;
  if (theme === "Dark") return true;
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? true;
}

const Shell: React.FC<{
  initialReady: boolean;
  platform: string;
  theme: ThemeMode;
  setTheme: (t: ThemeMode) => void;
  language: LanguageCode;
  setLanguage: (l: LanguageCode) => void;
  initialData: Awaited<ReturnType<typeof bridge.getInitialState>> | null;
}> = ({
  initialReady,
  platform,
  theme,
  setTheme,
  language,
  setLanguage,
  initialData,
}) => {
  const { tr } = useI18n();
  const [activePage, setActivePage] = useState<PageId>("dashboard");
  const [logsModalOpen, setLogsModalOpen] = useState(false);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [confirmDialog, setConfirmDialog] = useState<ConfirmDialogState | null>(null);

  // Devices & Tools
  const [tools, setTools] = useState<ToolsStatus>(
    initialData?.tools || {
      available: false,
      adb_version: "N/A",
      fastboot_version: "N/A",
      platform_tools_path: "",
    }
  );
  const [devices, setDevices] = useState<DeviceEntry[]>(initialData?.devices || []);
  const [activeSerial, setActiveSerial] = useState<string | null>(
    initialData?.active_serial || null
  );
  const [deviceInfo, setDeviceInfo] = useState<DeviceInfo | null>(
    initialData?.device_info || null
  );
  const [copiedSerial, setCopiedSerial] = useState(false);

  // Dashboard ROM & Flash
  const [rom, setRom] = useState<RomPackage | null>(initialData?.rom || null);
  const [romExtractStatus, setRomExtractStatus] = useState({
    active: false,
    progress: 0,
    text: "",
  });
  const [flashOptions, setFlashOptions] = useState<FlashOptions>(DEFAULT_OPTIONS);
  const [flashState, setFlashState] = useState<FlashVisualState>(
    initialData?.flash.state || "idle"
  );
  const [flashProgress, setFlashProgress] = useState(
    initialData?.flash.progress || 0
  );
  const [flashSteps, setFlashSteps] = useState<FlashStep[]>(
    initialData?.flash.steps || []
  );
  const [currentStepLabel, setCurrentStepLabel] = useState("");
  const [sparseInfo, setSparseInfo] = useState("");
  const [elapsedSec, setElapsedSec] = useState(initialData?.flash.elapsed_sec || 0);
  const [flashLogs, setFlashLogs] = useState<string[]>([]);
  const [otpModal, setOtpModal] = useState<{
    open: boolean;
    serial: string;
    codename: string;
    onVerified: () => void;
  } | null>(null);

  // ROM Library
  const [codenameQuery, setCodenameQuery] = useState("");
  const [romLibEntries, setRomLibEntries] = useState<RomLibEntry[]>(
    initialData?.romlib.entries || []
  );
  const [romLibBusy, setRomLibBusy] = useState(initialData?.romlib.busy || false);
  const [romLibProgress, setRomLibProgress] = useState(0);
  const [romLibSpeed, setRomLibSpeed] = useState("");
  const [romLibStatus, setRomLibStatus] = useState("");
  const [romLibDest, setRomLibDest] = useState(initialData?.romlib.dest || "");
  const [romLibExtract, setRomLibExtract] = useState(true);
  const [romLibOutFolder, setRomLibOutFolder] = useState(
    initialData?.romlib.output_folder || ""
  );
  const [romLibPendingConfig, setRomLibPendingConfig] = useState(
    initialData?.romlib.pending_config || ""
  );

  // Terminal
  const [termLines, setTermLines] = useState<string[]>([]);
  const [termBusy, setTermBusy] = useState(false);
  const [termInput, setTermInput] = useState("");
  const [dropActionInfo, setDropActionInfo] = useState<DroppedFileInfo | null>(null);

  // Scrcpy
  const [scrcpyPath, setScrcpyPath] = useState(initialData?.scrcpy.path || "");
  const [scrcpyRunning, setScrcpyRunning] = useState(
    initialData?.scrcpy.running || false
  );
  const [scrcpyLogs, setScrcpyLogs] = useState<string[]>([]);

  // Drivers
  const [drvInstalling, setDrvInstalling] = useState(false);
  const [drvChecking, setDrvChecking] = useState(false);
  const [drvProgress, setDrvProgress] = useState(0);
  const [drvLogs, setDrvLogs] = useState<string[]>([]);

  // Settings PT download
  const [ptDl, setPtDl] = useState({ active: false, value: 0, status: "" });

  // Global drag-drop visual indicator
  const [dropHover, setDropHover] = useState(false);
  const dragCounter = useRef(0);
  const flashOptionsRef = useRef(flashOptions);

  useEffect(() => {
    flashOptionsRef.current = flashOptions;
  }, [flashOptions]);

  const pushToast = useCallback(
    (kind: ToastItem["kind"], title: string, message?: string) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setToasts((prev) => [...prev.slice(-3), { id, kind, title, message }]);
      window.setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id));
      }, 4200);
    },
    []
  );

  // Flash elapsed timer
  useEffect(() => {
    if (flashState !== "running") return;
    const timer = window.setInterval(() => {
      setElapsedSec((s) => s + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [flashState]);

  // Preview upcoming steps whenever ROM or options change while idle
  useEffect(() => {
    if (!rom || flashState === "running") return;
    bridge.previewFlashPlan(flashOptions).then((res) => {
      if (res?.steps) {
        setFlashSteps(
          res.steps.map((s: { index: number; label: string }) => ({
            index: s.index,
            label: s.label,
            status: 0,
          }))
        );
      }
    });
  }, [rom, flashOptions, flashState]);

  // Bridge event subscriptions
  useEffect(() => {
    if (!initialReady) return;
    let active = true;
    let receivedLiveDeviceEvent = false;
    const unsubs = [
      onBridgeEvent("devices:updated", (p) => {
        receivedLiveDeviceEvent = true;
        setDevices(p.devices || []);
        setActiveSerial(p.active_serial ?? null);
        if (p.device_info !== undefined) setDeviceInfo(p.device_info);
      }),
      onBridgeEvent("device:info", (p) => {
        setDeviceInfo(p.info || null);
        if (p.device?.serial) {
          setDevices((prev) =>
            prev.some((d) => d.serial === p.device.serial) ? prev : [...prev, p.device]
          );
          setActiveSerial((prev) => prev ?? p.device.serial);
        }
      }),
      onBridgeEvent("tools:updated", (p) => {
        setTools(p);
      }),
      onBridgeEvent("rom:loaded", (p) => {
        setRom(p.rom || null);
        if (!p.rom) setFlashSteps([]);
      }),
      onBridgeEvent("rom:error", (p) => {
        pushToast("error", tr("Invalid file"), p.error);
      }),
      onBridgeEvent("rom:extract_progress", (p) => {
        setRomExtractStatus({
          active: true,
          progress: p.progress ?? 0,
          text: p.status || tr("Extracting"),
        });
      }),
      onBridgeEvent("rom:extract_done", (p) => {
        setRomExtractStatus({ active: false, progress: 0, text: "" });
        if (!p.ok && p.error) {
          pushToast("error", tr("Cannot extract ROM"), p.error);
        }
      }),
      onBridgeEvent("flash:state", (p) => {
        setFlashState(p.state);
        if (p.clear_log) {
          setFlashLogs([]);
          setElapsedSec(0);
          setFlashProgress(0);
          setSparseInfo("");
        }
      }),
      onBridgeEvent("flash:steps", (p) => {
        setFlashSteps(p.steps || []);
        setElapsedSec(0);
        setFlashProgress(0);
        setSparseInfo("");
        setCurrentStepLabel(tr("Starting..."));
      }),
      onBridgeEvent("flash:step", (p) => {
        setFlashSteps((prev) => {
          const next = [...prev];
          if (next[p.index]) {
            next[p.index] = { ...next[p.index], status: p.status };
            if (p.status === 1) {
              setCurrentStepLabel(next[p.index].label);
              setSparseInfo("");
            }
          }
          return next;
        });
      }),
      onBridgeEvent("flash:progress", (p) => {
        setFlashProgress(p.value ?? 0);
      }),
      onBridgeEvent("flash:sparse", (p) => {
        setSparseInfo(`${p.partition} — part ${p.current}/${p.total}`);
      }),
      onBridgeEvent("flash:log", (p) => {
        if (Array.isArray(p.lines) && p.lines.length) {
          setFlashLogs((prev) => [...prev, ...p.lines].slice(-4000));
        }
      }),
      onBridgeEvent("flash:finished", (p) => {
        setFlashState(p.ok ? "success" : "error");
        setSparseInfo("");
        if (p.ok) {
          setFlashProgress(100);
          setCurrentStepLabel(tr("Flash completed"));
          setFlashSteps((prev) => prev.map((s) => ({ ...s, status: 2 })));
          pushToast("success", tr("Flash ROM successful! 🎉"), p.message);
        } else {
          setCurrentStepLabel(p.message || tr("Failed"));
          pushToast("error", tr("Flash Error"), p.message);
        }
      }),
      onBridgeEvent("flash:mode_required", (p) => {
        const isBootloader = p.target === "bootloader";
        setConfirmDialog({
          title: isBootloader ? tr("Bootloader Required") : tr("FastbootD Required"),
          message: p.message,
          confirmLabel: isBootloader
            ? tr("Reboot to Bootloader")
            : tr("Reboot to FastbootD"),
          cancelLabel: tr("Cancel"),
          onConfirm: () => {
            bridge.switchModeAndWait(p.serial, p.target, p.options || flashOptionsRef.current);
          },
        });
      }),
      onBridgeEvent("flash:mode_switched", (p) => {
        if (!p.ok) {
          pushToast("error", tr("Error"), p.error);
          return;
        }
        setConfirmDialog({
          title: tr("Start Flash"),
          message: tr(
            "Device successfully entered {0}.\n\nStart flashing ROM?",
            p.mode_name
          ),
          confirmLabel: tr("Start Flash ROM"),
          cancelLabel: tr("Cancel"),
          onConfirm: () => {
            bridge.continueAfterModeSwitch(
              p.serial,
              p.options || flashOptionsRef.current,
              null
            );
          },
        });
      }),
      onBridgeEvent("flash:lk_confirm", (p) => {
        const parts: string[] = p.partitions || [];
        setConfirmDialog({
          title: tr("LK Partition Warning"),
          message: tr(
            "LK partition detected ({0}).\n\nFlashing LK may brick the device if the version is wrong.\n\nDo you want to flash this partition?",
            parts.join(", ")
          ),
          confirmLabel: tr("Flash LK"),
          cancelLabel: tr("Skip"),
          danger: true,
          onConfirm: () => {
            bridge.continueAfterModeSwitch(
              p.serial,
              p.options || flashOptionsRef.current,
              parts
            );
          },
          onCancel: () => {
            bridge.continueAfterModeSwitch(
              p.serial,
              p.options || flashOptionsRef.current,
              []
            );
          },
        });
      }),
      onBridgeEvent("flash:ask_continue", (p) => {
        setConfirmDialog({
          title: tr("Flash failed"),
          message: tr(
            "Step '{0}' failed.\n\nDo you want to skip and continue flashing the remaining partitions?",
            p.step
          ),
          confirmLabel: tr("Continue"),
          cancelLabel: tr("Stop flashing"),
          danger: true,
          onConfirm: () => bridge.replyFlashContinue(true),
          onCancel: () => bridge.replyFlashContinue(false),
        });
      }),
      onBridgeEvent("app:confirm_close", () => {
        setConfirmDialog({
          title: tr("Flash in progress"),
          message: tr(
            "A ROM flash is still running.\n\nClosing the tool now will interrupt it and may brick your device.\n\nDo you really want to close?"
          ),
          confirmLabel: tr("Close anyway"),
          cancelLabel: tr("Keep flashing"),
          danger: true,
          onConfirm: () => {
            setConfirmDialog({
              title: tr("Confirm once more"),
              message: tr(
                "Last warning: your device is being flashed right now.\n\nConfirm again to abort the flash and close the tool."
              ),
              confirmLabel: tr("Yes, abort the flash"),
              cancelLabel: tr("Keep flashing"),
              danger: true,
              onConfirm: () => {
                bridge.forceCloseApp();
              },
            });
          },
        });
      }),
      onBridgeEvent("romlib:busy", (p) => setRomLibBusy(Boolean(p.busy))),
      onBridgeEvent("romlib:progress", (p) => setRomLibProgress(p.value ?? 0)),
      onBridgeEvent("romlib:speed", (p) => setRomLibSpeed(p.text || "")),
      onBridgeEvent("romlib:status", (p) => setRomLibStatus(p.text || "")),
      onBridgeEvent("romlib:codename_detected", (p) => {
        setCodenameQuery(p.codename || "");
        const label =
          !p.name || p.name === "N/A"
            ? p.codename
            : `${p.codename} (${p.name})`;
        setRomLibStatus(tr("Device codename: {0}", label));
        pushToast("success", tr("Device detected"), tr("Codename: {0}", label));
      }),
      onBridgeEvent("romlib:entries", (p) => {
        const list: RomLibEntry[] = p.entries || [];
        setRomLibEntries(list);
        if (list.length) {
          const msg = tr("Found {0} ROM(s).", list.length);
          setRomLibStatus(msg);
          pushToast("success", tr("Found ROM"), msg);
        } else {
          const msg = tr("No matching ROM found. Try another codename.");
          setRomLibStatus(msg);
          pushToast("warning", tr("No ROM found"), msg);
        }
      }),
      onBridgeEvent("romlib:ready", (p) => {
        setRomLibPendingConfig(p.config_path || "");
        setRomLibOutFolder(p.output_folder || "");
        setRomLibStatus(p.message || "");
        pushToast("success", tr("ROM ready"), p.message);
      }),
      onBridgeEvent("romlib:error", (p) => {
        setRomLibStatus(p.error || "");
        pushToast("error", tr("Error"), p.error);
      }),
      onBridgeEvent("terminal:busy", (p) => setTermBusy(Boolean(p.busy))),
      onBridgeEvent("terminal:output", (p) => {
        if (Array.isArray(p.lines) && p.lines.length) {
          setTermLines((prev) => [...prev, ...p.lines].slice(-4000));
        }
      }),
      onBridgeEvent("scrcpy:state", (p) => setScrcpyRunning(Boolean(p.running))),
      onBridgeEvent("scrcpy:log", (p) => {
        if (p.line) setScrcpyLogs((prev) => [...prev, p.line].slice(-500));
      }),
      onBridgeEvent("driver:busy", (p) => {
        setDrvInstalling(Boolean(p.busy));
        if (p.progress !== undefined) setDrvProgress(p.progress);
      }),
      onBridgeEvent("driver:checking", (p) => setDrvChecking(Boolean(p.checking))),
      onBridgeEvent("driver:progress", (p) => setDrvProgress(p.value ?? 0)),
      onBridgeEvent("driver:log", (p) => {
        if (p.clear) {
          setDrvLogs(p.line ? [p.line] : []);
        } else if (p.line) {
          setDrvLogs((prev) => [...prev, p.line]);
        }
      }),
      onBridgeEvent("driver:done", (p) => {
        pushToast(p.ok ? "success" : "error", p.ok ? tr("Success") : tr("Error"), p.message);
      }),
      onBridgeEvent("pt:progress", (p) => {
        setPtDl((prev) => ({
          active: p.active ?? prev.active,
          value: p.value ?? prev.value,
          status: p.status ?? prev.status,
        }));
      }),
      onBridgeEvent("pt:done", (p) => {
        setPtDl({ active: false, value: 0, status: "" });
        if (p.tools) setTools(p.tools);
        pushToast(p.ok ? "success" : "error", p.ok ? tr("Completed!") : tr("Error"), p.message);
      }),
    ];
    bridge.syncUiReady().then((res) => {
      if (!active || receivedLiveDeviceEvent || !res) return;
      if (Array.isArray(res.devices)) {
        setDevices(res.devices);
        setActiveSerial(res.active_serial ?? null);
        if (res.device_info !== undefined) {
          setDeviceInfo(res.device_info);
        }
      }
    });
    return () => {
      active = false;
      for (const unsub of unsubs) unsub();
    };
  }, [initialReady, pushToast, tr]);

  // Native drag & drop events from PyWebView full path bridge
  useEffect(() => {
    const unsubDrop = onBridgeEvent("app:file_dropped", async (p) => {
      dragCounter.current = 0;
      setDropHover(false);
      const firstPath: string | undefined = p?.paths?.[0];
      if (!firstPath) return;
      if (activePage === "terminal") {
        const res = await bridge.terminalInspectDrop(firstPath);
        if (res?.ok && res.is_path) {
          setDropActionInfo(res.info);
        }
      } else {
        setActivePage("dashboard");
        const res = await bridge.loadRomPath(firstPath);
        if (!res?.ok && res?.error && !res?.extracting) {
          pushToast("error", tr("Invalid file"), res.error);
        }
      }
    });

    const onDragEnter = (e: DragEvent) => {
      e.preventDefault();
      dragCounter.current += 1;
      setDropHover(true);
    };
    const onDragLeave = (e: DragEvent) => {
      e.preventDefault();
      dragCounter.current = Math.max(0, dragCounter.current - 1);
      if (dragCounter.current === 0) setDropHover(false);
    };
    const onDragOver = (e: DragEvent) => {
      e.preventDefault();
    };
    const onDrop = (e: DragEvent) => {
      e.preventDefault();
      dragCounter.current = 0;
      setDropHover(false);
    };

    window.addEventListener("dragenter", onDragEnter);
    window.addEventListener("dragleave", onDragLeave);
    window.addEventListener("dragover", onDragOver);
    window.addEventListener("drop", onDrop);
    return () => {
      unsubDrop();
      window.removeEventListener("dragenter", onDragEnter);
      window.removeEventListener("dragleave", onDragLeave);
      window.removeEventListener("dragover", onDragOver);
      window.removeEventListener("drop", onDrop);
    };
  }, [activePage, pushToast, tr]);

  const resolvedDark = useMemo(() => resolveDarkMode(theme), [theme]);

  // Actions
  const handleStartFlash = async () => {
    const pre = await bridge.preflightFlash(flashOptions);
    if (!pre?.ok) {
      pushToast("error", tr("Error"), pre?.error || tr("Unknown error"));
      return;
    }

    let msg = pre.warning_prefix || "";
    if (pre.is_adb) {
      msg += tr(
        "Device is in {0} mode (ADB).\nIt will automatically reboot to Bootloader to flash.\n\n",
        (pre.device?.state || "system").toUpperCase()
      );
    }
    msg += tr("Flashing ROM will overwrite your current OS.");
    if (pre.wipe_data) {
      msg += tr("\n\n⚠ CLEAN FLASH: All data will be wiped!");
    }
    msg += tr("\n\nWill flash {0} partitions.\nContinue?", pre.partition_count);

    setConfirmDialog({
      title: tr("Confirm Flash ROM"),
      message: msg,
      confirmLabel: tr("Flash"),
      cancelLabel: tr("Cancel"),
      danger: Boolean(pre.wipe_data),
      onConfirm: () => {
        const proceed = () => {
          bridge.startFlash(flashOptions, null);
        };
        if (pre.otp_required) {
          setOtpModal({
            open: true,
            serial: pre.device?.serial || "",
            codename: pre.device_info?.codename || "",
            onVerified: () => {
              setOtpModal(null);
              proceed();
            },
          });
        } else {
          proceed();
        }
      },
    });
  };

  const handleReboot = async (target: string) => {
    const res = await bridge.rebootDevice(target);
    if (res?.ok) {
      pushToast("success", res.title || tr("Command sent"), res.message);
    } else {
      pushToast("error", res?.title || tr("Failed"), res?.message || res?.error);
    }
  };

  const handleToggleTheme = () => {
    const next: ThemeMode = resolvedDark ? "Light" : "Dark";
    setTheme(next);
    bridge.setTheme(next);
  };

  const handleToggleLanguage = () => {
    const next: LanguageCode = language === "vi" ? "en" : "vi";
    setLanguage(next);
    bridge.setLanguage(next);
    pushToast("success", tr("Success"), tr("Language changed successfully."));
  };

  return (
    <div className="app-shell">
      <Sidebar
        activePage={activePage}
        onSelectPage={setActivePage}
        flashState={flashState}
        flashProgress={flashProgress}
        romLibBusy={romLibBusy}
        romLibProgress={romLibProgress}
        onOpenCmd={async () => {
          const res = await bridge.openCmd();
          if (!res?.ok && res?.error) {
            pushToast("error", tr("Error"), res.error);
          }
        }}
        onOpenLogs={() => setLogsModalOpen(true)}
      />

      <div className="workspace-column">
        <TopHardwareBar
          devices={devices}
          activeSerial={activeSerial}
          deviceInfo={deviceInfo}
          tools={tools}
          busy={flashState === "running"}
          copiedSerial={copiedSerial}
          resolvedDark={resolvedDark}
          language={language}
          onSelectDevice={(serial) => bridge.selectDevice(serial)}
          onRefreshDevices={() => bridge.refreshDevices()}
          onCopySerial={(serial) => {
            navigator.clipboard.writeText(serial);
            setCopiedSerial(true);
            pushToast("success", tr("Serial copied"), serial);
            window.setTimeout(() => setCopiedSerial(false), 1800);
          }}
          onReboot={handleReboot}
          onNavigate={setActivePage}
          onToggleTheme={handleToggleTheme}
          onToggleLanguage={handleToggleLanguage}
        />

        <main className="main-viewport">
        {activePage === "dashboard" && (
          <DashboardPage
            devices={devices}
            activeSerial={activeSerial}
            deviceInfo={deviceInfo}
            rom={rom}
            romExtractStatus={romExtractStatus}
            options={flashOptions}
            onChangeOptions={setFlashOptions}
            flashState={flashState}
            flashProgress={flashProgress}
            flashSteps={flashSteps}
            currentStepLabel={currentStepLabel}
            sparseInfo={sparseInfo}
            elapsedSec={elapsedSec}
            logLines={flashLogs}
            onPickRomFile={async () => {
              const res = await bridge.pickRomFile();
              if (!res?.ok && !res?.cancelled && res?.error) {
                pushToast("error", tr("Invalid file"), res.error);
              }
            }}
            onPickRomFolder={() => bridge.pickRomFolder()}
            onClearRom={() => bridge.clearRom()}
            onStartFlash={handleStartFlash}
            onCancelFlash={() => bridge.cancelFlash()}
            onCopyLog={() => {
              navigator.clipboard.writeText(flashLogs.join("\n"));
              pushToast("success", tr("Copied"));
            }}
            onClearLog={() => setFlashLogs([])}
            onExportLog={async () => {
              const res = await bridge.exportFlashLog(flashLogs.join("\n"));
              if (res?.ok) {
                pushToast("success", tr("Saved"), res.filename);
              } else if (!res?.cancelled && res?.error) {
                pushToast("error", tr("Error"), res.error);
              }
            }}
            dropHover={dropHover}
          />
        )}

        {activePage === "romlib" && (
          <RomLibraryPage
            codenameQuery={codenameQuery}
            onChangeCodenameQuery={setCodenameQuery}
            entries={romLibEntries}
            busy={romLibBusy}
            progress={romLibProgress}
            speed={romLibSpeed}
            statusText={romLibStatus}
            dest={romLibDest}
            onChangeDest={(v) => {
              setRomLibDest(v);
              bridge.romlibSetDest(v);
            }}
            extractAfterDownload={romLibExtract}
            onToggleExtract={setRomLibExtract}
            has7z={initialData?.romlib.has_7z ?? true}
            outputFolder={romLibOutFolder}
            pendingConfig={romLibPendingConfig}
            onDetectCodename={async () => {
              const res = await bridge.romlibDetectCodename();
              if (!res?.ok && res?.error) pushToast("error", tr("Error"), res.error);
            }}
            onSearch={async () => {
              const res = await bridge.romlibSearch(codenameQuery);
              if (!res?.ok && res?.error) pushToast("warning", tr("Nothing to search"), res.error);
            }}
            onPickDest={async () => {
              const res = await bridge.romlibPickDest();
              if (res?.ok && res.dest) setRomLibDest(res.dest);
            }}
            onDownload={async (entryId) => {
              setRomLibOutFolder("");
              setRomLibPendingConfig("");
              setRomLibProgress(0);
              const res = await bridge.romlibDownload(entryId, romLibDest, romLibExtract);
              if (!res?.ok && res?.error) pushToast("error", tr("Error"), res.error);
            }}
            onPickLocalArchive={async () => {
              const res = await bridge.romlibPickLocalArchive();
              if (!res?.ok && !res?.cancelled && res?.error) {
                pushToast("error", tr("Error"), res.error);
              }
            }}
            onCancel={() => bridge.romlibCancel()}
            onOpenFolder={() => bridge.openFolder(romLibOutFolder)}
            onUseInDashboard={async () => {
              await bridge.romlibUseInDashboard();
              setActivePage("dashboard");
            }}
          />
        )}

        {activePage === "terminal" && (
          <TerminalPage
            lines={termLines}
            busy={termBusy}
            inputValue={termInput}
            onChangeInput={setTermInput}
            onRunCommand={async (cmd) => {
              const res = await bridge.terminalRun(cmd);
              if (!res?.ok && res?.error) {
                pushToast("warning", tr("Error"), res.error);
                return false;
              }
              return true;
            }}
            onStop={() => bridge.terminalStop()}
            onCopy={() => {
              navigator.clipboard.writeText(termLines.join("\n"));
              pushToast("success", tr("Copied"));
            }}
            onClear={() => setTermLines([])}
            onPickFile={async () => {
              const res = await bridge.terminalPickFile();
              if (res?.ok && res.is_path) setDropActionInfo(res.info);
            }}
            dropHover={dropHover}
          />
        )}

        {activePage === "scrcpy" && (
          <ScrcpyPage
            scrcpyPath={scrcpyPath}
            running={scrcpyRunning}
            logs={scrcpyLogs}
            onRefresh={async () => {
              const res = await bridge.scrcpyRefresh();
              setScrcpyPath(res?.path || "");
              if (res?.ok) {
                pushToast("success", tr("Found!"), `Scrcpy: ${res.path}`);
              } else {
                pushToast("warning", tr("Not found"), tr("Please download scrcpy and try again."));
              }
            }}
            onOpenDownloads={() => bridge.scrcpyOpenDownloads()}
            onStart={async (opts) => {
              setScrcpyLogs([]);
              const res = await bridge.scrcpyStart(opts);
              if (!res?.ok && res?.error) pushToast("error", tr("Error"), res.error);
            }}
            onStop={() => bridge.scrcpyStop()}
          />
        )}

        {activePage === "drivers" && (
          <DriversPage
            platform={platform}
            installing={drvInstalling}
            checking={drvChecking}
            progress={drvProgress}
            logs={drvLogs}
            onInstall={async () => {
              setDrvLogs([]);
              setDrvProgress(0);
              const res = await bridge.driverInstall();
              if (!res?.ok && res?.error) pushToast("error", tr("Error"), res.error);
            }}
            onCheck={async () => {
              const res = await bridge.driverCheck();
              if (!res?.ok && res?.error) pushToast("error", tr("Error"), res.error);
            }}
          />
        )}

        {activePage === "settings" && (
          <SettingsPage
            tools={tools}
            ptDownload={ptDl}
            theme={theme}
            language={language}
            onVerifyTools={async () => {
              const st = await bridge.settingsVerifyTools();
              if (st) setTools(st);
            }}
            onPickToolsFolder={async () => {
              const res = await bridge.settingsPickPlatformTools();
              if (res?.ok && res.tools) {
                setTools(res.tools);
                pushToast("success", tr("Saved"), tr("Path: {0}", res.tools.platform_tools_path));
              }
            }}
            onDownloadTools={async () => {
              const res = await bridge.settingsDownloadPlatformTools();
              if (!res?.ok && res?.error) pushToast("info", tr("Downloading"), res.error);
            }}
            onChangeTheme={(t) => {
              setTheme(t);
              bridge.setTheme(t);
            }}
            onChangeLanguage={(l) => {
              setLanguage(l);
              bridge.setLanguage(l);
              pushToast("success", tr("Success"), tr("Language changed successfully."));
            }}
          />
        )}
      </main>
      </div>

      <ConfirmModal state={confirmDialog} onClose={() => setConfirmDialog(null)} />

      <LogsModal
        open={logsModalOpen}
        flashLogs={flashLogs}
        flashRunning={flashState === "running"}
        onCopy={(content) => {
          navigator.clipboard.writeText(content);
          pushToast("success", tr("Copied"));
        }}
        onExportLog={async (content) => {
          const res = await bridge.exportFlashLog(content);
          if (res?.ok) {
            pushToast("success", tr("Saved"), res.filename);
          } else if (!res?.cancelled && res?.error) {
            pushToast("error", tr("Error"), res.error);
          }
        }}
        onNotify={pushToast}
        onClose={() => setLogsModalOpen(false)}
      />

      <OtpModal
        open={Boolean(otpModal?.open)}
        serial={otpModal?.serial || ""}
        codename={otpModal?.codename || ""}
        onVerified={() => otpModal?.onVerified()}
        onCancel={() => {
          setOtpModal(null);
          pushToast(
            "error",
            tr("Verification Error"),
            tr("Flash cancelled because OTP was not verified.")
          );
        }}
      />

      <DropActionModal
        info={dropActionInfo}
        onConfirm={(action, command) => {
          if (action === "insert") {
            setTermInput((prev) =>
              prev ? (prev.endsWith(" ") ? prev + command : `${prev} ${command}`) : command
            );
          } else {
            bridge.terminalRun(command);
          }
        }}
        onClose={() => setDropActionInfo(null)}
      />

      <div className="toast-stack" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`}>
            {t.kind === "success" ? (
              <CheckCircle2 size={15} color="var(--success)" />
            ) : t.kind === "error" ? (
              <AlertCircle size={15} color="var(--danger)" />
            ) : t.kind === "warning" ? (
              <AlertTriangle size={15} color="var(--warning)" />
            ) : (
              <Info size={15} color="var(--info)" />
            )}
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ fontWeight: 600 }}>{t.title}</div>
              {t.message && (
                <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 2 }}>
                  {t.message}
                </div>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};

export function App() {
  const [ready, setReady] = useState(false);
  const [initialData, setInitialData] =
    useState<Awaited<ReturnType<typeof bridge.getInitialState>> | null>(null);
  const [startupError, setStartupError] = useState<string | null>(null);
  const [theme, setTheme] = useState<ThemeMode>("Dark");
  const [language, setLanguage] = useState<LanguageCode>("vi");

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const hasPy = await waitForBridge();
        const state = await bridge.getInitialState();
        if (!active) return;
        if (!state || typeof state !== "object") {
          throw new Error("Invalid initial state received from backend.");
        }
        setInitialData(state);
        setTheme(state.theme || "Dark");
        setLanguage(state.language || "vi");
        setReady(hasPy || true);
      } catch (err) {
        if (!active) return;
        const msg = err instanceof Error ? err.message : String(err);
        console.error("Failed to initialize UR Tools UI:", err);
        setStartupError(msg || "Unknown initialization error");
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const apply = () => {
      const dark = resolveDarkMode(theme);
      document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
      if (ready) {
        bridge.syncResolvedTheme(dark);
      }
    };
    apply();
    const mq = window.matchMedia?.("(prefers-color-scheme: dark)");
    if (mq && theme === "System") {
      mq.addEventListener("change", apply);
      return () => mq.removeEventListener("change", apply);
    }
  }, [theme, ready]);

  if (startupError) {
    return (
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          width: "100%",
          height: "100%",
          padding: 24,
          background: "var(--bg-ground, #0b0d12)",
          color: "var(--text-primary, #f5f7fa)",
          textAlign: "center",
          gap: 12,
        }}
      >
        <AlertCircle size={32} color="var(--danger, #f05252)" />
        <div style={{ fontSize: 16, fontWeight: 700 }}>
          UR Tools — Không thể khởi động giao diện
        </div>
        <div
          style={{
            maxWidth: 520,
            fontSize: 13,
            color: "var(--text-secondary, #9ca6b8)",
            wordBreak: "break-word",
          }}
        >
          {startupError}
        </div>
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => window.location.reload()}
        >
          Tải lại
        </button>
      </div>
    );
  }

  if (!initialData) {
    return (
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          width: "100%",
          height: "100%",
          background: "var(--bg-ground, #000000)",
          color: "var(--text-secondary, #9ca6b8)",
          fontSize: 13,
          gap: 8,
        }}
      >
        <span>Đang khởi động UR Tools...</span>
      </div>
    );
  }

  const translations = initialData.translations || {};

  return (
    <I18nProvider lang={language} translations={translations}>
      <Shell
        initialReady={ready}
        platform={initialData.platform || "win32"}
        theme={theme}
        setTheme={setTheme}
        language={language}
        setLanguage={setLanguage}
        initialData={initialData}
      />
    </I18nProvider>
  );
}

export default App;
