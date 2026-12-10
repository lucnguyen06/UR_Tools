import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Check,
  Copy,
  Download,
  FileCode2,
  Folder,
  FolderOpen,
  RefreshCw,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { bridge } from "../bridge/client";
import { useI18n } from "../i18n/useI18n";
import type { DroppedFileInfo, RunLogEntry, ToastItem } from "../types";

export interface ConfirmDialogState {
  title: string;
  message: string;
  confirmLabel: string;
  cancelLabel: string;
  danger?: boolean;
  onConfirm: () => void;
  onCancel?: () => void;
}

export const ConfirmModal: React.FC<{
  state: ConfirmDialogState | null;
  onClose: () => void;
}> = ({ state, onClose }) => {
  useEffect(() => {
    if (!state) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        state.onCancel?.();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [state, onClose]);

  if (!state) return null;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true">
      <div className="modal-card">
        <div className="modal-head">
          <AlertTriangle
            size={17}
            strokeWidth={1.8}
            color={state.danger ? "var(--danger)" : "var(--warning)"}
          />
          <span>{state.title}</span>
        </div>
        <div className="modal-body">{state.message}</div>
        <div className="modal-foot">
          <button
            type="button"
            className="btn"
            onClick={() => {
              state.onCancel?.();
              onClose();
            }}
          >
            {state.cancelLabel}
          </button>
          <button
            type="button"
            className={`btn ${state.danger ? "btn-danger" : "btn-primary"}`}
            onClick={() => {
              onClose();
              state.onConfirm();
            }}
          >
            {state.confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
};

export const OtpModal: React.FC<{
  open: boolean;
  serial: string;
  codename: string;
  onVerified: () => void;
  onCancel: () => void;
}> = ({ open, serial, codename, onVerified, onCancel }) => {
  const { tr } = useI18n();
  const [sessionCode, setSessionCode] = useState("");
  const [otpInput, setOtpInput] = useState("");
  const [status, setStatus] = useState("");
  const [statusTone, setStatusTone] = useState<"error" | "info">("error");
  const [busy, setBusy] = useState(false);
  const [locked, setLocked] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!open) return;
    setOtpInput("");
    setStatus("");
    setLocked(false);
    setBusy(true);
    bridge.otpInit(serial, codename).then((res) => {
      setSessionCode(res.session_code || "");
      if (!res.ok && res.error) {
        setStatusTone("error");
        setStatus(res.error);
      }
      setBusy(false);
    });
  }, [open, serial, codename]);

  if (!open) return null;

  const handleCopy = () => {
    if (!sessionCode) return;
    navigator.clipboard.writeText(sessionCode);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  const handleVerify = async () => {
    if (busy || locked) return;
    setBusy(true);
    setStatusTone("info");
    setStatus(tr("Verifying..."));
    const res = await bridge.otpVerify(sessionCode, otpInput, serial, codename);
    setBusy(false);
    if (res.ok) {
      onVerified();
      return;
    }
    setStatusTone("error");
    setStatus(res.error || tr("Verification failed"));
    if (res.locked) setLocked(true);
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true">
      <div className="modal-card">
        <div className="modal-head">
          <ShieldCheck size={17} strokeWidth={1.8} color="var(--accent)" />
          <span>{tr("OTP Verification")}</span>
        </div>
        <div className="modal-body">
          <div>{tr("Please open the Web Dashboard to get the OTP.\n\nFlash code:")}</div>
          <div className="row-gap" style={{ justifyContent: "space-between" }}>
            <code className="mono" style={{ fontWeight: 700, fontSize: 12.5 }}>
              {sessionCode || "..."}
            </code>
            <button type="button" className="btn btn-sm" onClick={handleCopy}>
              {copied ? <Check size={12} /> : <Copy size={12} />}
              <span>{copied ? tr("Copied!") : tr("Copy Flash Code")}</span>
            </button>
          </div>
          <input
            type="text"
            className="input mono"
            disabled={locked}
            placeholder={tr("Enter OTP code")}
            value={otpInput}
            onChange={(e) => setOtpInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleVerify()}
          />
          {status && (
            <div
              style={{
                color: statusTone === "error" ? "var(--danger)" : "var(--accent)",
                fontSize: 12,
              }}
            >
              {status}
            </div>
          )}
        </div>
        <div className="modal-foot">
          <button type="button" className="btn" onClick={onCancel}>
            {tr("Cancel")}
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy || locked}
            onClick={handleVerify}
          >
            {tr("Confirm")}
          </button>
        </div>
      </div>
    </div>
  );
};

export const DropActionModal: React.FC<{
  info: DroppedFileInfo | null;
  onConfirm: (action: string, command: string) => void;
  onClose: () => void;
}> = ({ info, onConfirm, onClose }) => {
  const { tr } = useI18n();
  const [action, setAction] = useState("insert");
  const [partition, setPartition] = useState("");
  const [dest, setDest] = useState("");
  const [preview, setPreview] = useState("");

  useEffect(() => {
    if (!info) return;
    setAction(info.actions[0]?.key || "insert");
    setPartition(info.default_partition || "");
    setDest(info.default_dest || "/sdcard/Download/");
  }, [info]);

  useEffect(() => {
    if (!info) return;
    let active = true;
    bridge.terminalBuildDropCmd(info.path, action, partition, dest).then((res) => {
      if (active && res?.command) setPreview(res.command);
    });
    return () => {
      active = false;
    };
  }, [info, action, partition, dest]);

  if (!info) return null;

  const activeItem = info.actions.find((a) => a.key === action);
  const invalid =
    (action === "flash" && !partition.trim()) ||
    (action === "push" && !dest.trim());

  const submit = async () => {
    if (invalid) return;
    const res = await bridge.terminalBuildDropCmd(info.path, action, partition, dest);
    onConfirm(action, res?.command || preview);
    onClose();
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true">
      <div className="modal-card" style={{ maxWidth: 520 }}>
        <div className="modal-head">
          <FileCode2 size={17} strokeWidth={1.8} color="var(--accent)" />
          <span>{tr("Dropped file")}</span>
        </div>
        <div className="modal-body">
          <div>
            <div style={{ fontWeight: 600, color: "var(--text-primary)" }}>{info.name}</div>
            <div className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
              {info.size_text ? `${info.path}  ·  ${info.size_text}` : info.path}
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            {info.actions.map((item) => (
              <label
                key={item.key}
                className={`radio-option ${action === item.key ? "selected" : ""}`}
              >
                <input
                  type="radio"
                  name="dropAction"
                  checked={action === item.key}
                  onChange={() => setAction(item.key)}
                />
                <span>{item.label}</span>
              </label>
            ))}
          </div>

          {action === "flash" && (
            <input
              type="text"
              className="input mono"
              placeholder={tr("Partition name (e.g. boot, vbmeta)")}
              value={partition}
              onChange={(e) => setPartition(e.target.value)}
            />
          )}

          {action === "push" && (
            <input
              type="text"
              className="input mono"
              placeholder={tr("Destination path on device (e.g. /sdcard/Download/)")}
              value={dest}
              onChange={(e) => setDest(e.target.value)}
            />
          )}

          {activeItem?.hint && (
            <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>{activeItem.hint}</div>
          )}

          <div>
            <div style={{ fontSize: 11, color: "var(--text-muted)", marginBottom: 4 }}>
              {tr("Command Preview")}
            </div>
            <div
              className="console-box mono"
              style={{ minHeight: "auto", padding: "8px 10px", fontSize: 11.5 }}
            >
              {preview}
            </div>
          </div>
        </div>
        <div className="modal-foot">
          <button type="button" className="btn" onClick={onClose}>
            {tr("Cancel")}
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={invalid}
            onClick={submit}
          >
            {tr("Confirm")}
          </button>
        </div>
      </div>
    </div>
  );
};

export const LogsModal: React.FC<{
  open: boolean;
  flashLogs: string[];
  flashRunning: boolean;
  onCopy: (content: string) => void;
  onExportLog: (content: string) => void;
  onNotify?: (
    kind: ToastItem["kind"],
    title: string,
    message?: string
  ) => void;
  onClose: () => void;
}> = ({
  open,
  flashLogs,
  flashRunning,
  onCopy,
  onExportLog,
  onNotify,
  onClose,
}) => {
  const { tr } = useI18n();
  const [files, setFiles] = useState<RunLogEntry[]>([]);
  const [activeFilename, setActiveFilename] = useState("");
  const [logsDir, setLogsDir] = useState("");
  const [selectedFilename, setSelectedFilename] = useState("");
  const [content, setContent] = useState("");
  const [loadingList, setLoadingList] = useState(false);
  const [loadingContent, setLoadingContent] = useState(false);

  const loadList = useCallback(async (preferred?: string) => {
    setLoadingList(true);
    try {
      const res = await bridge.logsList();
      if (!res?.ok) return;
      const list = res.files || [];
      setFiles(list);
      setActiveFilename(res.active || "");
      setLogsDir(res.dir || "");
      setSelectedFilename((prev) => {
        const candidate = preferred ?? prev;
        if (candidate && list.some((item) => item.filename === candidate)) {
          return candidate;
        }
        if (res.active && list.some((item) => item.filename === res.active)) {
          return res.active;
        }
        return list[0]?.filename || "";
      });
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    loadList();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, loadList, onClose]);

  useEffect(() => {
    if (!open) return;
    if (!selectedFilename) {
      setContent("");
      return;
    }
    let cancelled = false;
    setLoadingContent(true);
    bridge
      .logsRead(selectedFilename)
      .then((res) => {
        if (cancelled) return;
        if (res?.ok) {
          setContent(res.content || "");
        } else {
          setContent("");
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingContent(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, selectedFilename]);

  useEffect(() => {
    if (!open || !flashRunning || !activeFilename) return;
    if (selectedFilename !== activeFilename) return;
    let cancelled = false;
    bridge.logsRead(activeFilename).then((res) => {
      if (!cancelled && res?.ok) {
        setContent(res.content || "");
      }
    });
    return () => {
      cancelled = true;
    };
  }, [open, flashRunning, activeFilename, selectedFilename, flashLogs.length]);

  if (!open) return null;

  const isViewingActive = Boolean(
    activeFilename && selectedFilename === activeFilename
  );
  const displayContent =
    content || (isViewingActive ? flashLogs.join("\n") : "");
  const displayLines = displayContent ? displayContent.split(/\r?\n/) : [];
  const hasDeletable = files.some((f) => f.filename !== activeFilename);

  const statusMeta = (status: RunLogEntry["status"]) => {
    if (status === "ok") return { label: tr("Passed"), cls: "badge-success" };
    if (status === "fail") return { label: tr("Failed"), cls: "badge-danger" };
    if (status === "aborted")
      return { label: tr("Aborted"), cls: "badge-warning" };
    if (status === "running")
      return { label: tr("Running"), cls: "badge-info" };
    return { label: "LOG", cls: "badge-neutral" };
  };

  const handleDelete = async () => {
    if (!selectedFilename || isViewingActive) return;
    const res = await bridge.logsDelete(selectedFilename);
    if (!res?.ok) {
      onNotify?.("error", tr("Error"), res?.error);
      return;
    }
    const nextList = res.files || [];
    setFiles(nextList);
    setSelectedFilename(nextList[0]?.filename || "");
    onNotify?.("success", tr("Deleted"), selectedFilename);
  };

  const handleClearAll = async () => {
    const res = await bridge.logsClearAll();
    if (!res?.ok) return;
    const nextList = res.files || [];
    setFiles(nextList);
    setSelectedFilename(nextList[0]?.filename || "");
    onNotify?.(
      "success",
      tr("Deleted"),
      tr("Cleared {0} log file(s).", res.deleted ?? 0)
    );
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true">
      <div className="modal-card" style={{ maxWidth: 920 }}>
        <div className="modal-head" style={{ justifyContent: "space-between" }}>
          <div className="row-gap">
            <Folder size={17} strokeWidth={1.8} color="var(--accent)" />
            <span>{tr("Logs")}</span>
            <span className="badge badge-neutral tabular">{files.length}</span>
          </div>
          <div className="row-gap">
            <button
              type="button"
              className="btn btn-sm"
              disabled={loadingList}
              onClick={() => loadList(selectedFilename)}
            >
              <RefreshCw
                size={13}
                className={loadingList ? "spin" : undefined}
              />
              <span>{tr("Refresh")}</span>
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => bridge.logsOpenFolder()}
              title={logsDir || tr("Open Logs Folder")}
            >
              <FolderOpen size={13} />
              <span>{tr("Open folder")}</span>
            </button>
          </div>
        </div>

        <div className="modal-body">
          {logsDir && (
            <div
              className="mono"
              style={{
                fontSize: 11,
                color: "var(--text-muted)",
                overflow: "hidden",
                textOverflow: "ellipsis",
                whiteSpace: "nowrap",
              }}
              title={logsDir}
            >
              {logsDir}
            </div>
          )}

          <div className="logs-history-layout">
            <div className="logs-run-list" aria-label={tr("Saved Runs")}>
              {files.length === 0 ? (
                <div
                  style={{
                    padding: "24px 12px",
                    textAlign: "center",
                    fontSize: 12,
                    color: "var(--text-muted)",
                  }}
                >
                  {tr(
                    "No saved run logs yet. Each flash run is automatically saved here."
                  )}
                </div>
              ) : (
                files.map((entry) => {
                  const st = statusMeta(entry.status);
                  const selected = entry.filename === selectedFilename;
                  return (
                    <button
                      key={entry.filename}
                      type="button"
                      className={`logs-run-item ${selected ? "selected" : ""}`}
                      onClick={() => setSelectedFilename(entry.filename)}
                      title={entry.filename}
                    >
                      <div className="logs-run-top">
                        <span className="logs-run-title mono">
                          {entry.codename || entry.filename}
                        </span>
                        <span className={`badge ${st.cls}`}>{st.label}</span>
                      </div>
                      <div className="logs-run-meta mono tabular">
                        <span>{entry.modified_text}</span>
                        <span>{entry.size_text}</span>
                      </div>
                    </button>
                  );
                })
              )}
            </div>

            <div className="console-box" style={{ height: 370 }}>
              {!selectedFilename ? (
                <span style={{ color: "var(--text-muted)" }}>
                  {tr("Select a run to view its log.")}
                </span>
              ) : loadingContent && displayLines.length === 0 ? (
                <span style={{ color: "var(--text-muted)" }}>...</span>
              ) : displayLines.length === 0 ? (
                <span style={{ color: "var(--text-muted)" }}>
                  {tr("No log content.")}
                </span>
              ) : (
                displayLines.map((line, i) => {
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
          </div>
        </div>

        <div className="modal-foot" style={{ justifyContent: "space-between" }}>
          <div className="row-gap">
            <button
              type="button"
              className="btn btn-sm"
              disabled={!displayContent}
              onClick={() => onCopy(displayContent)}
            >
              <Copy size={13} />
              <span>{tr("Copy Log")}</span>
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={!selectedFilename || isViewingActive}
              onClick={handleDelete}
            >
              <Trash2 size={13} />
              <span>{tr("Delete")}</span>
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={!hasDeletable}
              onClick={handleClearAll}
            >
              <Trash2 size={13} />
              <span>{tr("Clear All")}</span>
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={!displayContent}
              onClick={() => onExportLog(displayContent)}
            >
              <Download size={13} />
              <span>{tr("Export Log")}</span>
            </button>
          </div>
          <button type="button" className="btn btn-primary" onClick={onClose}>
            {tr("Close")}
          </button>
        </div>
      </div>
    </div>
  );
};
