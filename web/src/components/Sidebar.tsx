import React from "react";
import {
  ArrowUpCircle,
  CloudDownload,
  Folder,
  Settings,
  Smartphone,
  Terminal,
  Wrench,
} from "lucide-react";
import { useI18n } from "../i18n/useI18n";
import type { FlashVisualState, PageId } from "../types";

interface SidebarProps {
  activePage: PageId;
  onSelectPage: (page: PageId) => void;
  flashState: FlashVisualState;
  flashProgress: number;
  romLibBusy: boolean;
  romLibProgress: number;
  onOpenCmd: () => void;
  onOpenLogs: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  activePage,
  onSelectPage,
  flashState,
  flashProgress,
  romLibBusy,
  romLibProgress,
  onOpenCmd,
  onOpenLogs,
}) => {
  const { tr } = useI18n();

  const primaryNav: Array<{
    id: PageId;
    label: string;
    icon: React.ElementType;
    colorClass: string;
    pill?: string;
  }> = [
    {
      id: "dashboard",
      label: tr("Flash ROM"),
      icon: ArrowUpCircle,
      colorClass: "nav-icon--blue",
      pill: flashState === "running" ? `${flashProgress}%` : undefined,
    },
    {
      id: "romlib",
      label: tr("ROM Library"),
      icon: CloudDownload,
      colorClass: "nav-icon--green",
      pill: romLibBusy ? `${romLibProgress}%` : undefined,
    },
    {
      id: "scrcpy",
      label: tr("Scrcpy"),
      icon: Smartphone,
      colorClass: "nav-icon--teal",
    },
    {
      id: "drivers",
      label: tr("Drivers"),
      icon: Wrench,
      colorClass: "nav-icon--amber",
    },
  ];

  return (
    <aside className="sidebar">
      <div className="sidebar-top">
        <div className="sidebar-brand">
          <div className="sidebar-logo-tile">
            <img src="./logo.svg" alt="UR Tools" className="sidebar-logo-img" />
          </div>
          <div className="sidebar-brand-text">
            <span className="sidebar-brand-name">UR Tools</span>
            <span className="sidebar-brand-sub">ColorOS &amp; HyperOS</span>
          </div>
        </div>

        <div className="sidebar-divider" />

        <nav className="nav-list" aria-label="Main navigation">
          {primaryNav.map(({ id, label, icon: Icon, colorClass, pill }) => (
            <button
              key={id}
              type="button"
              className={`nav-item ${activePage === id ? "active" : ""}`}
              onClick={() => onSelectPage(id)}
              title={label}
            >
              <span className="nav-item-main">
                <Icon
                  size={18}
                  strokeWidth={2}
                  className={`nav-icon ${colorClass}`}
                />
                <span className="nav-item-label">{label}</span>
              </span>
              {pill && (
                <span className="nav-badge-wrap badge badge-accent tabular">
                  {pill}
                </span>
              )}
            </button>
          ))}
        </nav>
      </div>

      <div className="sidebar-footer">
        <div className="sidebar-divider" style={{ margin: "2px 2px" }} />

        <button
          type="button"
          className="sidebar-pill-btn sidebar-pill-btn--full"
          onClick={onOpenCmd}
          title="CMD"
        >
          <Terminal size={15} strokeWidth={1.85} />
          <span className="sidebar-pill-label">CMD</span>
        </button>

        <div className="sidebar-bottom-pills">
          <button
            type="button"
            className="sidebar-pill-btn"
            onClick={onOpenLogs}
            title={tr("Logs")}
          >
            <Folder size={15} strokeWidth={1.85} />
            <span className="sidebar-pill-label">{tr("Logs")}</span>
          </button>

          <button
            type="button"
            className={`sidebar-pill-btn ${activePage === "settings" ? "active" : ""}`}
            onClick={() => onSelectPage("settings")}
            title={tr("Settings")}
          >
            <Settings size={15} strokeWidth={1.85} />
            <span className="sidebar-pill-label">{tr("Settings")}</span>
          </button>
        </div>
      </div>
    </aside>
  );
};
