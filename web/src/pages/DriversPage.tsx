import React, { useEffect, useRef } from "react";
import { Cpu, Download, Search } from "lucide-react";
import { useI18n } from "../i18n/useI18n";

interface DriversPageProps {
  platform: string;
  installing: boolean;
  checking: boolean;
  progress: number;
  logs: string[];
  onInstall: () => void;
  onCheck: () => void;
}

export const DriversPage: React.FC<DriversPageProps> = ({
  platform,
  installing,
  checking,
  progress,
  logs,
  onInstall,
  onCheck,
}) => {
  const { tr } = useI18n();
  const isWindows = platform === "win32";
  const logRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight;
    }
  }, [logs]);

  return (
    <div className="page-scroll">
      <div className="stack-page">
        <div className="page-header">
          <div>
            <h1 className="page-title">{tr("USB Driver")}</h1>
            <p className="page-subtitle">{tr("Android Driver Management")}</p>
          </div>
        </div>

        <section className="panel">
          <div className="panel-header">
            <div className="panel-title">
              <Cpu size={15} color="var(--accent)" />
              <span>{tr("Android Driver Management")}</span>
            </div>
          </div>

          <div className="setting-row">
            <div>
              <div style={{ fontWeight: 600 }}>
                {tr("Download & Install Google USB Driver")}
              </div>
              <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                {tr(
                  "Automatically download and install Google's USB driver so your PC can detect the device. Requires Administrator privileges."
                )}
              </div>
            </div>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!isWindows || installing}
              onClick={onInstall}
            >
              <Download size={14} />
              <span>{tr("Install")}</span>
            </button>
          </div>

          <div className="setting-row">
            <div>
              <div style={{ fontWeight: 600 }}>{tr("Check Drivers on This PC")}</div>
              <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                {tr("Check whether the system has detected the ADB/Fastboot driver.")}
              </div>
            </div>
            <button
              type="button"
              className="btn"
              disabled={!isWindows || checking}
              onClick={onCheck}
            >
              <Search size={14} />
              <span>{tr("Verify")}</span>
            </button>
          </div>

          {installing && (
            <div className="panel-section">
              <div className="row-gap">
                <div className="progress-track flex-1">
                  <div className="progress-fill" style={{ width: `${progress}%` }} />
                </div>
                <span className="mono tabular" style={{ fontSize: 12 }}>
                  {progress}%
                </span>
              </div>
            </div>
          )}
        </section>

        <section className="panel">
          <div className="panel-header">
            <div className="panel-title">
              <span>{tr("Details")}</span>
            </div>
          </div>
          <div className="panel-body">
            <div ref={logRef} className="console-box" style={{ height: 280 }}>
              {!isWindows ? (
                <span>
                  {tr("This USB Driver installation feature is only supported on Windows.")}
                </span>
              ) : logs.length === 0 ? (
                <span style={{ color: "var(--text-muted)" }}>
                  {tr("Driver logs will appear here.")}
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
