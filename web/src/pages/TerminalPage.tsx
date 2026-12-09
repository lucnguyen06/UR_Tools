import React, { useEffect, useRef, useState } from "react";
import {
  Copy,
  FilePlus2,
  Play,
  Square,
  Terminal as TerminalIcon,
  Trash2,
  Upload,
} from "lucide-react";
import { useI18n } from "../i18n/useI18n";

interface TerminalPageProps {
  lines: string[];
  busy: boolean;
  inputValue: string;
  onChangeInput: (val: string) => void;
  onRunCommand: (cmd: string) => Promise<boolean>;
  onStop: () => void;
  onCopy: () => void;
  onClear: () => void;
  onPickFile: () => void;
  dropHover: boolean;
}

const QUICK_COMMANDS = [
  "adb devices",
  "fastboot devices",
  "fastboot getvar all",
  "adb shell getprop ro.product.device",
  "fastboot reboot bootloader",
  "fastboot reboot fastboot",
];

export const TerminalPage: React.FC<TerminalPageProps> = ({
  lines,
  busy,
  inputValue,
  onChangeInput,
  onRunCommand,
  onStop,
  onCopy,
  onClear,
  onPickFile,
  dropHover,
}) => {
  const { tr } = useI18n();
  const [history, setHistory] = useState<string[]>([]);
  const [historyIdx, setHistoryIdx] = useState(-1);
  const [draft, setDraft] = useState("");
  const outRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (outRef.current) {
      outRef.current.scrollTop = outRef.current.scrollHeight;
    }
  }, [lines]);

  const execute = async (raw?: string) => {
    const cmd = (raw ?? inputValue).trim();
    if (!cmd || busy) return;
    const ok = await onRunCommand(cmd);
    if (ok && raw === undefined) {
      setHistory((prev) =>
        prev[prev.length - 1] === cmd ? prev : [...prev, cmd]
      );
      setHistoryIdx(-1);
      setDraft("");
      onChangeInput("");
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      e.preventDefault();
      execute();
      return;
    }
    if (e.key === "ArrowUp") {
      if (!history.length) return;
      e.preventDefault();
      if (historyIdx === -1) {
        setDraft(inputValue);
        const nextIdx = history.length - 1;
        setHistoryIdx(nextIdx);
        onChangeInput(history[nextIdx]);
      } else if (historyIdx > 0) {
        const nextIdx = historyIdx - 1;
        setHistoryIdx(nextIdx);
        onChangeInput(history[nextIdx]);
      }
      return;
    }
    if (e.key === "ArrowDown") {
      if (historyIdx < 0) return;
      e.preventDefault();
      const nextIdx = historyIdx + 1;
      if (nextIdx >= history.length) {
        setHistoryIdx(-1);
        onChangeInput(draft);
      } else {
        setHistoryIdx(nextIdx);
        onChangeInput(history[nextIdx]);
      }
    }
  };

  return (
    <div className="terminal-full">
      {dropHover && (
        <div className="drop-overlay">
          <Upload size={26} />
          <span>{tr("Drop file to choose ADB/Fastboot action")}</span>
        </div>
      )}

      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">{tr("Terminal")}</h1>
          <p className="page-subtitle">
            {tr("Tip: drag & drop a file or path here to flash, sideload or push it.")}
          </p>
        </div>

        <div className="row-gap">
          <button
            type="button"
            className="btn btn-sm"
            disabled={busy}
            onClick={onPickFile}
          >
            <FilePlus2 size={13} />
            <span>{tr("Browse File")}</span>
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={onCopy}
          >
            <Copy size={13} />
            <span>{tr("Copy Log")}</span>
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={onClear}
          >
            <Trash2 size={13} />
            <span>{tr("Clear Log")}</span>
          </button>
        </div>
      </div>

      <div className="chip-bar">
        <span style={{ fontSize: 11.5, color: "var(--text-muted)", marginRight: 2 }}>
          {tr("Quick Commands")}:
        </span>
        {QUICK_COMMANDS.map((cmd) => (
          <button
            key={cmd}
            type="button"
            className="cmd-chip"
            disabled={busy}
            onClick={() => execute(cmd)}
          >
            {cmd}
          </button>
        ))}
      </div>

      <div ref={outRef} className="console-box" style={{ flex: 1 }}>
        {lines.length === 0 ? (
          <span style={{ color: "var(--text-muted)" }}>
            {tr("No terminal output yet. Type a command below or drag a file here.")}
          </span>
        ) : (
          lines.map((line, i) => {
            const t = line.trim();
            let cls = "";
            if (t.startsWith("❯") || t.startsWith("──")) cls = "log-line-step";
            else if (t.startsWith("✔")) cls = "log-line-ok";
            else if (t.startsWith("✖")) cls = "log-line-err";
            return (
              <div key={i} className={cls}>
                {line || "\u00A0"}
              </div>
            );
          })
        )}
      </div>

      <div className="terminal-input-bar">
        <TerminalIcon size={15} color="var(--accent)" />
        <input
          type="text"
          className="terminal-input"
          disabled={busy}
          placeholder={tr("Enter command (e.g. adb devices)...")}
          value={inputValue}
          onChange={(e) => onChangeInput(e.target.value)}
          onKeyDown={handleKeyDown}
        />
        <button
          type="button"
          className="btn btn-primary"
          disabled={busy || !inputValue.trim()}
          onClick={() => execute()}
        >
          <Play size={13} />
          <span>{tr("Run")}</span>
        </button>
        <button
          type="button"
          className="btn btn-danger"
          disabled={!busy}
          onClick={onStop}
        >
          <Square size={13} />
          <span>{tr("Stop")}</span>
        </button>
      </div>
    </div>
  );
};
