import React from "react";
import { CheckCircle2, Download, Folder, Languages, Palette, Wrench } from "lucide-react";
import { useI18n } from "../i18n/useI18n";
import type { LanguageCode, ThemeMode, ToolsStatus } from "../types";

interface SettingsPageProps {
  tools: ToolsStatus;
  ptDownload: { active: boolean; value: number; status: string };
  theme: ThemeMode;
  language: LanguageCode;
  onVerifyTools: () => void;
  onPickToolsFolder: () => void;
  onDownloadTools: () => void;
  onChangeTheme: (theme: ThemeMode) => void;
  onChangeLanguage: (lang: LanguageCode) => void;
}

const THEMES: Array<{ key: ThemeMode; labelKey: string }> = [
  { key: "Dark", labelKey: "Dark" },
  { key: "Light", labelKey: "Light" },
  { key: "System", labelKey: "System (Auto)" },
];

export const SettingsPage: React.FC<SettingsPageProps> = ({
  tools,
  ptDownload,
  theme,
  language,
  onVerifyTools,
  onPickToolsFolder,
  onDownloadTools,
  onChangeTheme,
  onChangeLanguage,
}) => {
  const { tr } = useI18n();

  return (
    <div className="page-scroll">
      <div className="stack-page">
        <div className="page-header">
          <div>
            <h1 className="page-title">{tr("Settings")}</h1>
            <p className="page-subtitle">{tr("ADB & Fastboot Tools")}</p>
          </div>
        </div>

        <section className="panel">
          <div className="panel-header">
            <div className="panel-title">
              <Wrench size={15} color="var(--accent)" />
              <span>{tr("ADB & Fastboot Tools")}</span>
            </div>
            <span className={`badge ${tools.available ? "badge-success" : "badge-warning"}`}>
              {tools.available ? tr("Ready") : tr("Not found")}
            </span>
          </div>

          <div className="setting-row">
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ fontWeight: 600 }}>{tr("ADB & Fastboot Version")}</div>
              <div
                className="mono"
                style={{ fontSize: 11.5, color: "var(--text-secondary)", marginTop: 2 }}
              >
                {tools.available
                  ? `ADB: ${tools.adb_version}  |  Fastboot: ${tools.fastboot_version}`
                  : tr("Not found. Pick path or download.")}
              </div>
            </div>
            <button type="button" className="btn" onClick={onVerifyTools}>
              <CheckCircle2 size={14} />
              <span>{tr("Verify")}</span>
            </button>
          </div>

          <div className="setting-row">
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ fontWeight: 600 }}>{tr("Platform Tools Path")}</div>
              <div
                className="mono"
                style={{ fontSize: 11.5, color: "var(--text-secondary)", marginTop: 2 }}
              >
                {tools.platform_tools_path || tr("Not configured...")}
              </div>
            </div>
            <button type="button" className="btn" onClick={onPickToolsFolder}>
              <Folder size={14} />
              <span>{tr("Select Folder")}</span>
            </button>
          </div>

          <div className="setting-row">
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ fontWeight: 600 }}>{tr("Auto Download Platform Tools")}</div>
              <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                {tr("Download latest from Google.")}
              </div>
            </div>
            <button
              type="button"
              className="btn btn-primary"
              disabled={ptDownload.active}
              onClick={onDownloadTools}
            >
              <Download size={14} />
              <span>{tr("Download")}</span>
            </button>
          </div>

          {ptDownload.active && (
            <div className="panel-section" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <div className="row-gap" style={{ justifyContent: "space-between" }}>
                <span style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                  {ptDownload.status}
                </span>
                <span className="mono tabular" style={{ fontSize: 12 }}>
                  {ptDownload.value}%
                </span>
              </div>
              <div className="progress-track">
                <div className="progress-fill" style={{ width: `${ptDownload.value}%` }} />
              </div>
            </div>
          )}
        </section>

        <section className="panel">
          <div className="panel-header">
            <div className="panel-title">
              <Palette size={15} color="var(--accent)" />
              <span>{tr("Appearance & Language")}</span>
            </div>
          </div>

          <div className="setting-row">
            <div>
              <div style={{ fontWeight: 600 }}>{tr("Theme")}</div>
              <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                {tr("Select light or dark theme.")}
              </div>
            </div>
            <div className="chip-bar">
              {THEMES.map((item) => (
                <button
                  key={item.key}
                  type="button"
                  className={`btn btn-sm ${
                    theme === item.key ? "btn-active-toggle" : ""
                  }`}
                  onClick={() => onChangeTheme(item.key)}
                >
                  {tr(item.labelKey)}
                </button>
              ))}
            </div>
          </div>

          <div className="setting-row">
            <div>
              <div style={{ fontWeight: 600 }}>{tr("Language")}</div>
              <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                {tr("Change application language.")}
              </div>
            </div>
            <div className="chip-bar">
              <button
                type="button"
                className={`btn btn-sm ${language === "vi" ? "btn-active-toggle" : ""}`}
                onClick={() => onChangeLanguage("vi")}
              >
                <Languages size={13} />
                <span>{tr("Vietnamese")}</span>
              </button>
              <button
                type="button"
                className={`btn btn-sm ${language === "en" ? "btn-active-toggle" : ""}`}
                onClick={() => onChangeLanguage("en")}
              >
                <Languages size={13} />
                <span>{tr("English")}</span>
              </button>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
};
