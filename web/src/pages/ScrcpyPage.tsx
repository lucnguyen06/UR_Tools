import React, { useEffect, useRef, useState } from "react";
import {
  ExternalLink,
  Play,
  RefreshCw,
  Smartphone,
  Square,
} from "lucide-react";
import { SwitchToggle } from "../components/SwitchToggle";
import { useI18n } from "../i18n/useI18n";

interface ScrcpyPageProps {
  scrcpyPath: string;
  running: boolean;
  logs: string[];
  onRefresh: () => void;
  onOpenDownloads: () => void;
  onStart: (opts: {
    max_size: string;
    bitrate: number;
    stay_awake: boolean;
    borderless: boolean;
    always_top: boolean;
  }) => void;
  onStop: () => void;
}

const SIZE_OPTIONS = ["default", "640", "800", "1024", "1280", "1920"];

export const ScrcpyPage: React.FC<ScrcpyPageProps> = ({
  scrcpyPath,
  running,
  logs,
  onRefresh,
  onOpenDownloads,
  onStart,
  onStop,
}) => {
  const { tr } = useI18n();
  const [maxSize, setMaxSize] = useState("default");
  const [bitrate, setBitrate] = useState(8);
  const [stayAwake, setStayAwake] = useState(false);
  const [borderless, setBorderless] = useState(false);
  const [alwaysTop, setAlwaysTop] = useState(false);
  const logRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight;
    }
  }, [logs]);

  const installed = Boolean(scrcpyPath);

  return (
    <div className="page-scroll">
      <div className="stack-page">
        <div className="page-header">
          <div>
            <h1 className="page-title">{tr("Scrcpy - Screen Mirroring")}</h1>
            <p className="page-subtitle">
              {running ? tr("Mirroring active") : tr("Ready to mirror")}
            </p>
          </div>
          <span className={`badge ${running ? "badge-success" : installed ? "badge-neutral" : "badge-warning"}`}>
            {running ? tr("Running") : installed ? tr("Ready") : tr("Not found")}
          </span>
        </div>

        <section className="panel">
          <div className="panel-body row-gap" style={{ justifyContent: "space-between" }}>
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ fontWeight: 600, marginBottom: 2 }}>
                {installed ? tr("Scrcpy found: {0}", scrcpyPath) : tr("Scrcpy is not installed.")}
              </div>
              {!installed && (
                <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                  {tr(
                    "Scrcpy not found.\n\nPlease download scrcpy and extract it to 'scrcpy/' in the app directory,\nor install scrcpy to system PATH."
                  )}
                </div>
              )}
            </div>
            <div className="row-gap">
              {!installed && (
                <button type="button" className="btn" onClick={onOpenDownloads}>
                  <ExternalLink size={14} />
                  <span>{tr("Open Scrcpy Download Page")}</span>
                </button>
              )}
              <button type="button" className="btn" onClick={onRefresh}>
                <RefreshCw size={14} />
                <span>{tr("Check again")}</span>
              </button>
            </div>
          </div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <div className="panel-title">
              <Smartphone size={15} color="var(--accent)" />
              <span>{tr("Display Options")}</span>
            </div>
          </div>

          <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div className="row-gap" style={{ justifyContent: "space-between" }}>
              <span style={{ fontWeight: 500 }}>{tr("Max Size:")}</span>
              <div className="chip-bar">
                {SIZE_OPTIONS.map((size) => (
                  <button
                    key={size}
                    type="button"
                    disabled={running}
                    className={`btn btn-sm ${
                      maxSize === size ? "btn-active-toggle" : ""
                    }`}
                    onClick={() => setMaxSize(size)}
                  >
                    <span className={size === "default" ? "" : "mono tabular"}>
                      {size === "default" ? tr("Default") : size}
                    </span>
                  </button>
                ))}
              </div>
            </div>

            <div className="row-gap" style={{ justifyContent: "space-between" }}>
              <span style={{ fontWeight: 500 }}>{tr("Bitrate (Mbps):")}</span>
              <div className="row-gap flex-1" style={{ justifyContent: "flex-end" }}>
                <input
                  type="range"
                  min={1}
                  max={32}
                  step={1}
                  disabled={running}
                  className="range-slider"
                  value={bitrate}
                  onChange={(e) => setBitrate(Number(e.target.value))}
                />
                <span className="badge badge-neutral mono tabular" style={{ minWidth: 68, justifyContent: "center" }}>
                  {bitrate} Mbps
                </span>
              </div>
            </div>

            <div className="options-grid" style={{ gridTemplateColumns: "repeat(3, minmax(0, 1fr))" }}>
              <SwitchToggle
                label={tr("Keep screen on")}
                checked={stayAwake}
                disabled={running}
                onChange={setStayAwake}
              />
              <SwitchToggle
                label={tr("Borderless")}
                checked={borderless}
                disabled={running}
                onChange={setBorderless}
              />
              <SwitchToggle
                label={tr("Always on top")}
                checked={alwaysTop}
                disabled={running}
                onChange={setAlwaysTop}
              />
            </div>

            <div className="row-gap" style={{ justifyContent: "flex-end" }}>
              <button
                type="button"
                className="btn btn-lg"
                disabled={!running}
                onClick={onStop}
              >
                <Square size={14} />
                <span>{tr("Stop Scrcpy")}</span>
              </button>
              <button
                type="button"
                className="btn btn-primary btn-lg"
                disabled={!installed || running}
                onClick={() =>
                  onStart({
                    max_size: maxSize,
                    bitrate,
                    stay_awake: stayAwake,
                    borderless,
                    always_top: alwaysTop,
                  })
                }
              >
                <Play size={14} />
                <span>{tr("Start Scrcpy")}</span>
              </button>
            </div>
          </div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <div className="panel-title">
              <span>{tr("Log")}</span>
            </div>
          </div>
          <div className="panel-body">
            <div ref={logRef} className="console-box" style={{ height: 210 }}>
              {logs.length === 0 ? (
                <span style={{ color: "var(--text-muted)" }}>
                  {tr("Scrcpy logs will appear here.")}
                </span>
              ) : (
                logs.map((line, i) => <div key={i}>{line}</div>)
              )}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
};
