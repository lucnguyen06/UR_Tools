import type { FlashOptions, InitialState, RunLogEntry } from "../types";

type EventListener = (payload: any) => void;

declare global {
  interface Window {
    pywebview?: {
      api: Record<string, (...args: any[]) => Promise<any>>;
    };
    __ntflash_emit?: (event: string, payload: any) => void;
  }
}

const listeners = new Map<string, Set<EventListener>>();
const REPLAY_STATE_EVENTS = new Set([
  "devices:updated",
  "device:info",
  "tools:updated",
  "rom:loaded",
  "app:language",
  "scrcpy:state",
]);
const pendingStateEvents = new Map<string, any>();

window.__ntflash_emit = (event: string, payload: any) => {
  const subs = listeners.get(event);
  if (!subs || subs.size === 0) {
    if (REPLAY_STATE_EVENTS.has(event)) {
      pendingStateEvents.set(event, payload);
    }
    return;
  }
  pendingStateEvents.delete(event);
  for (const fn of subs) {
    try {
      fn(payload);
    } catch (err) {
      console.error("Bridge listener error:", event, err);
    }
  }
};

export function onBridgeEvent(event: string, handler: EventListener): () => void {
  let set = listeners.get(event);
  if (!set) {
    set = new Set();
    listeners.set(event, set);
  }
  set.add(handler);
  if (pendingStateEvents.has(event)) {
    const queued = pendingStateEvents.get(event);
    pendingStateEvents.delete(event);
    try {
      handler(queued);
    } catch (err) {
      console.error("Bridge listener replay error:", event, err);
    }
  }
  return () => {
    set?.delete(handler);
  };
}

function getPyApi() {
  return window.pywebview?.api ?? null;
}

export async function waitForBridge(timeoutMs = 5000): Promise<boolean> {
  if (getPyApi()) return true;
  return new Promise((resolve) => {
    const start = Date.now();
    const onReady = () => {
      cleanup();
      resolve(true);
    };
    const timer = window.setInterval(() => {
      if (getPyApi()) {
        cleanup();
        resolve(true);
      } else if (Date.now() - start >= timeoutMs) {
        cleanup();
        resolve(false);
      }
    }, 40);
    const cleanup = () => {
      window.removeEventListener("pywebviewready", onReady);
      window.clearInterval(timer);
    };
    window.addEventListener("pywebviewready", onReady, { once: true });
  });
}

const MOCK_INITIAL_STATE: InitialState = {
  platform: "win32",
  os_label: "Windows · x86_64",
  language: "vi",
  languages: ["en", "vi"],
  translations: {},
  theme: "Dark",
  tools: {
    available: false,
    adb_version: "N/A",
    fastboot_version: "N/A",
    platform_tools_path: "",
  },
  devices: [],
  active_serial: null,
  device_info: null,
  rom: null,
  flash: {
    state: "idle",
    progress: 0,
    steps: [],
    elapsed_sec: 0,
  },
  romlib: {
    dest: "C:\\Users\\Downloads\\URTools\\ROMs",
    has_7z: true,
    busy: false,
    entries: [],
    output_folder: "",
    pending_config: "",
  },
  scrcpy: {
    path: "",
    running: false,
  },
};

async function call<T = any>(method: string, ...args: any[]): Promise<T> {
  const py = getPyApi();
  if (!py) {
    console.warn(`[bridge] standalone mode call ignored: ${method}`);
    if (method === "get_initial_state") {
      return MOCK_INITIAL_STATE as unknown as T;
    }
    if (method === "sync_ui_ready") {
      return { devices: [], active_serial: null, device_info: null } as unknown as T;
    }
    if (method === "logs_list") {
      return { ok: true, dir: "", active: "", files: [] } as unknown as T;
    }
    return { ok: false, error: "PyWebView backend unavailable in browser preview." } as unknown as T;
  }
  return py[method](...args);
}

export const bridge = {
  getInitialState: () => call<InitialState>("get_initial_state"),
  syncUiReady: () =>
    call<{ devices: any[]; active_serial: string | null; device_info: any }>("sync_ui_ready"),
  setTheme: (theme: string) => call("set_theme", theme),
  syncResolvedTheme: (isDark: boolean) => call("sync_resolved_theme", isDark),
  setLanguage: (lang: string) => call("set_language", lang),
  openExternalUrl: (url: string) => call("open_external_url", url),
  openFolder: (path: string) => call("open_folder", path),
  openCmd: () => call("open_cmd"),
  forceCloseApp: () => call("force_close_app"),

  logsList: () =>
    call<{ ok: boolean; dir: string; active: string; files: RunLogEntry[] }>("logs_list"),
  logsRead: (filename: string) =>
    call<{ ok: boolean; filename: string; content: string; error?: string }>(
      "logs_read",
      filename
    ),
  logsDelete: (filename: string) =>
    call<{ ok: boolean; files?: RunLogEntry[]; error?: string }>(
      "logs_delete",
      filename
    ),
  logsClearAll: () =>
    call<{ ok: boolean; deleted: number; files: RunLogEntry[] }>("logs_clear_all"),
  logsOpenFolder: () => call("logs_open_folder"),

  refreshDevices: () => call("refresh_devices"),
  selectDevice: (serial: string) => call("select_device", serial),
  rebootDevice: (target: string) => call("reboot_device", target),

  pickRomFile: () => call("pick_rom_file"),
  pickRomFolder: () => call("pick_rom_folder"),
  loadRomPath: (path: string) => call("load_rom_path", path),
  clearRom: () => call("clear_rom"),
  previewFlashPlan: (options: FlashOptions) => call("preview_flash_plan", options),
  preflightFlash: (options: FlashOptions) => call("preflight_flash", options),
  startFlash: (options: FlashOptions, approvedLk: string[] | null = null) =>
    call("start_flash", options, approvedLk),
  switchModeAndWait: (serial: string, target: string, options: FlashOptions) =>
    call("switch_mode_and_wait", serial, target, options),
  continueAfterModeSwitch: (
    serial: string,
    options: FlashOptions,
    approvedLk: string[] | null = null
  ) => call("continue_after_mode_switch", serial, options, approvedLk),
  cancelFlash: () => call("cancel_flash"),
  replyFlashContinue: (yes: boolean) => call("reply_flash_continue", yes),
  exportFlashLog: (content: string) => call("export_flash_log", content),
  otpInit: (serial: string, codename: string) => call("otp_init", serial, codename),
  otpVerify: (sessionCode: string, otpCode: string, serial: string, codename: string) =>
    call("otp_verify", sessionCode, otpCode, serial, codename),

  romlibDetectCodename: () => call("romlib_detect_codename"),
  romlibSearch: (query: string) => call("romlib_search", query),
  romlibPickDest: () => call("romlib_pick_dest"),
  romlibSetDest: (dest: string) => call("romlib_set_dest", dest),
  romlibDownload: (entryId: string, dest: string, extract: boolean) =>
    call("romlib_download", entryId, dest, extract),
  romlibPickLocalArchive: () => call("romlib_pick_local_archive"),
  romlibUseInDashboard: () => call("romlib_use_in_dashboard"),
  romlibCancel: () => call("romlib_cancel"),

  terminalRun: (cmd: string) => call("terminal_run", cmd),
  terminalStop: () => call("terminal_stop"),
  terminalInspectDrop: (path: string) => call("terminal_inspect_drop", path),
  terminalPickFile: () => call("terminal_pick_file"),
  terminalBuildDropCmd: (
    path: string,
    action: string,
    partition: string,
    dest: string
  ) => call("terminal_build_drop_cmd", path, action, partition, dest),

  scrcpyRefresh: () => call("scrcpy_refresh"),
  scrcpyStart: (options: {
    max_size: string;
    bitrate: number;
    stay_awake: boolean;
    borderless: boolean;
    always_top: boolean;
  }) => call("scrcpy_start", options),
  scrcpyStop: () => call("scrcpy_stop"),
  scrcpyOpenDownloads: () => call("scrcpy_open_downloads"),

  driverInstall: () => call("driver_install"),
  driverCheck: () => call("driver_check"),

  settingsVerifyTools: () => call("settings_verify_tools"),
  settingsPickPlatformTools: () => call("settings_pick_platform_tools"),
  settingsDownloadPlatformTools: () => call("settings_download_platform_tools"),
};
