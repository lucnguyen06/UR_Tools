import React, { useMemo, useState } from "react";
import {
  CloudDownload,
  FileArchive,
  Folder,
  FolderOpen,
  Search,
  Send,
  Smartphone,
  X,
} from "lucide-react";
import { SwitchToggle } from "../components/SwitchToggle";
import { useI18n } from "../i18n/useI18n";
import type { RomLibEntry } from "../types";

interface RomLibraryPageProps {
  codenameQuery: string;
  onChangeCodenameQuery: (v: string) => void;
  entries: RomLibEntry[];
  busy: boolean;
  progress: number;
  speed: string;
  statusText: string;
  dest: string;
  onChangeDest: (v: string) => void;
  extractAfterDownload: boolean;
  onToggleExtract: (v: boolean) => void;
  has7z: boolean;
  outputFolder: string;
  pendingConfig: string;
  onDetectCodename: () => void;
  onSearch: () => void;
  onPickDest: () => void;
  onDownload: (entryId: string) => void;
  onPickLocalArchive: () => void;
  onCancel: () => void;
  onOpenFolder: () => void;
  onUseInDashboard: () => void;
}

export const RomLibraryPage: React.FC<RomLibraryPageProps> = ({
  codenameQuery,
  onChangeCodenameQuery,
  entries,
  busy,
  progress,
  speed,
  statusText,
  dest,
  onChangeDest,
  extractAfterDownload,
  onToggleExtract,
  has7z,
  outputFolder,
  pendingConfig,
  onDetectCodename,
  onSearch,
  onPickDest,
  onDownload,
  onPickLocalArchive,
  onCancel,
  onOpenFolder,
  onUseInDashboard,
}) => {
  const { tr } = useI18n();
  const [filterText, setFilterText] = useState("");
  const [selectedOs, setSelectedOs] = useState<string>("ALL");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const availableOsVersions = useMemo(() => {
    const out: string[] = [];
    const seen = new Set<string>();
    for (const e of entries) {
      const os = (e.os_version || "").trim();
      if (os && !seen.has(os)) {
        seen.add(os);
        out.push(os);
      }
    }
    return out;
  }, [entries]);

  const effectiveOs = useMemo(() => {
    if (selectedOs !== "ALL" && availableOsVersions.includes(selectedOs)) {
      return selectedOs;
    }
    return "ALL";
  }, [availableOsVersions, selectedOs]);

  const filteredEntries = useMemo(() => {
    const kw = filterText.trim().toLowerCase();
    return entries.filter((e) => {
      if (effectiveOs !== "ALL" && (e.os_version || "").trim() !== effectiveOs) {
        return false;
      }
      if (!kw) return true;
      return (
        e.name.toLowerCase().includes(kw) ||
        e.path.toLowerCase().includes(kw) ||
        (e.os_version || "").toLowerCase().includes(kw)
      );
    });
  }, [entries, effectiveOs, filterText]);

  const effectiveSelectedId = useMemo(() => {
    if (selectedId && filteredEntries.some((e) => e.id === selectedId)) {
      return selectedId;
    }
    return filteredEntries[0]?.id ?? null;
  }, [filteredEntries, selectedId]);

  const hasOutput = Boolean(pendingConfig || outputFolder);

  return (
    <div className="page-scroll">
      <div className="stack-page">
        <div className="page-header">
          <div>
            <h1 className="page-title">{tr("ROM Library")}</h1>
            <p className="page-subtitle">
              {tr("Find a ROM by device codename, download and extract it automatically")}
            </p>
          </div>
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={onPickLocalArchive}
          >
            <FileArchive size={14} />
            <span>{tr("Select ROM archive and extract")}</span>
          </button>
        </div>

        <section className="panel">
          <div className="panel-header">
            <div className="panel-title">
              <Search size={15} color="var(--accent)" />
              <span>{tr("Find ROM by codename")}</span>
            </div>
            {entries.length > 0 && (
              <span className="badge badge-neutral tabular">
                {effectiveOs !== "ALL" || filterText.trim()
                  ? tr("{0}/{1} ROM(s) match.", filteredEntries.length, entries.length)
                  : tr("Found {0} ROM(s).", entries.length)}
              </span>
            )}
          </div>

          <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div className="row-gap">
              <input
                type="text"
                className="input mono flex-1"
                disabled={busy}
                placeholder={tr("Codename or model, e.g. myron")}
                value={codenameQuery}
                onChange={(e) => onChangeCodenameQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && !busy && onSearch()}
              />
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={onDetectCodename}
              >
                <Smartphone size={14} />
                <span>{tr("Detect from device")}</span>
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy}
                onClick={onSearch}
              >
                <Search size={14} />
                <span>{tr("Find matching ROM")}</span>
              </button>
            </div>

            {entries.length > 0 && (
              <div className="row-gap" style={{ flexWrap: "wrap" }}>
                {availableOsVersions.length > 1 && (
                  <div className="row-gap" style={{ flexWrap: "wrap", gap: 6 }}>
                    <button
                      type="button"
                      className={`btn btn-sm ${effectiveOs === "ALL" ? "btn-primary" : ""}`}
                      onClick={() => setSelectedOs("ALL")}
                    >
                      {tr("All")}
                    </button>
                    {availableOsVersions.map((osVer) => (
                      <button
                        key={osVer}
                        type="button"
                        className={`btn btn-sm ${effectiveOs === osVer ? "btn-primary" : ""}`}
                        onClick={() => setSelectedOs(osVer)}
                      >
                        {osVer}
                      </button>
                    ))}
                  </div>
                )}
                <input
                  type="text"
                  className="input flex-1"
                  style={{ minWidth: 180 }}
                  placeholder={tr("Filter ROMs...")}
                  value={filterText}
                  onChange={(e) => setFilterText(e.target.value)}
                />
              </div>
            )}

            <div className="partition-table-wrap" style={{ maxHeight: 260, marginTop: 0 }}>
              {filteredEntries.length === 0 ? (
                <div
                  style={{
                    padding: "28px 16px",
                    textAlign: "center",
                    color: "var(--text-muted)",
                    fontSize: 12.5,
                  }}
                >
                  {statusText || tr("Search Google Drive ROMs")}
                </div>
              ) : (
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>ROM</th>
                      <th>{tr("OS")}</th>
                      <th>{tr("Folder")}</th>
                      <th style={{ textAlign: "right" }}>{tr("Size")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredEntries.map((entry) => {
                      const active = entry.id === effectiveSelectedId;
                      return (
                        <tr
                          key={entry.id}
                          className={`clickable ${active ? "row-selected" : ""}`}
                          onClick={() => !busy && setSelectedId(entry.id)}
                          onDoubleClick={() => !busy && onDownload(entry.id)}
                        >
                          <td className="mono" style={{ fontWeight: active ? 600 : 400 }}>
                            {entry.name}
                          </td>
                          <td>
                            {entry.os_version ? (
                              <span className="badge badge-info mono">{entry.os_version}</span>
                            ) : (
                              <span style={{ color: "var(--text-muted)" }}>—</span>
                            )}
                          </td>
                          <td className="mono" style={{ color: "var(--text-secondary)", fontSize: 11.5 }}>
                            {entry.path || "—"}
                          </td>
                          <td className="mono tabular" style={{ textAlign: "right" }}>
                            {entry.size_text}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </div>
          </div>

          <div className="panel-section" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div className="row-gap">
              <span style={{ fontSize: 12, color: "var(--text-secondary)", minWidth: 110 }}>
                {tr("Download folder")}
              </span>
              <input
                type="text"
                className="input mono flex-1"
                disabled={busy}
                value={dest}
                onChange={(e) => onChangeDest(e.target.value)}
              />
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={onPickDest}
              >
                <Folder size={14} />
                <span>{tr("Browse")}</span>
              </button>
            </div>

            <div style={{ maxWidth: 380 }}>
              <SwitchToggle
                label={tr("Extract .zip / .7z after download")}
                checked={extractAfterDownload}
                disabled={busy}
                onChange={onToggleExtract}
              />
            </div>

            {!has7z && (
              <div style={{ fontSize: 11.5, color: "var(--warning)" }}>
                {tr("Extracting .7z needs py7zr or 7z.exe next to the app.")}
              </div>
            )}

            <div className="row-gap">
              <div className="progress-track flex-1">
                <div className="progress-fill" style={{ width: `${progress}%` }} />
              </div>
              <span className="mono tabular" style={{ fontSize: 12, minWidth: 42, textAlign: "right" }}>
                {progress}%
              </span>
              {speed && (
                <span className="badge badge-info mono tabular">{speed}</span>
              )}
            </div>

            <div
              className="row-gap"
              style={{ justifyContent: "space-between", alignItems: "center" }}
            >
              <span style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                {statusText || tr("Ready.")}
              </span>

              <div className="row-gap">
                <button
                  type="button"
                  className="btn"
                  disabled={!busy}
                  onClick={onCancel}
                >
                  <X size={14} />
                  <span>{tr("Cancel")}</span>
                </button>

                {hasOutput && (
                  <>
                    <button
                      type="button"
                      className="btn"
                      onClick={onOpenFolder}
                    >
                      <FolderOpen size={14} />
                      <span>{tr("Open folder")}</span>
                    </button>
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={onUseInDashboard}
                    >
                      <Send size={14} />
                      <span>{tr("Use in Dashboard")}</span>
                    </button>
                  </>
                )}

                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy || !effectiveSelectedId}
                  onClick={() => effectiveSelectedId && onDownload(effectiveSelectedId)}
                >
                  <CloudDownload size={14} />
                  <span>{tr("Download & Extract")}</span>
                </button>
              </div>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
};
