export type PageId =
  | "dashboard"
  | "romlib"
  | "terminal"
  | "scrcpy"
  | "drivers"
  | "settings";

export type ThemeMode = "Dark" | "Light" | "System";
export type LanguageCode = "vi" | "en";
export type FlashVisualState = "idle" | "running" | "success" | "error" | "extracting";

export interface DeviceEntry {
  serial: string;
  state: string;
  mode: "ADB" | "FASTBOOT" | string;
}

export interface DeviceInfo {
  serial: string;
  mode: string;
  name: string;
  codename: string;
  bootloader: string;
  slot: string;
}

export interface ToolsStatus {
  available: boolean;
  adb_version: string;
  fastboot_version: string;
  platform_tools_path: string;
}

export interface RomMetadataItem {
  key: string;
  label: string;
  value: string;
}

export interface RomMetadataSection {
  section: string;
  label: string;
  items: RomMetadataItem[];
}

export interface RomImage {
  partition: string;
  path: string;
  name: string;
  folder_type: string;
  size_bytes: number;
  is_lk: boolean;
  is_preloader: boolean;
  is_modem: boolean;
  is_optional: boolean;
}

export interface RomPackage {
  source_path: string;
  rom_dir: string;
  is_folder: boolean;
  brand: string;
  codename: string;
  codenames: string[];
  metadata: RomMetadataSection[];
  rom_dirs: Record<string, string>;
  images: RomImage[];
  total_size_bytes: number;
  error: string;
}

export interface FlashOptions {
  wipe_data: boolean;
  erase_frp: boolean;
  skip_firmware: boolean;
  skip_lk: boolean;
  skip_preloader: boolean;
  skip_modem: boolean;
  auto_reboot: boolean;
  fix_fake_lock: boolean;
  fix_fastbootd: boolean;
}

export interface FlashStep {
  index: number;
  label: string;
  status: number; // 0 pending, 1 running, 2 success, 3 failed
}

export interface RomLibEntry {
  id: string;
  name: string;
  path: string;
  os_version?: string;
  size?: number | string | null;
  size_text: string;
}

export interface DropActionItem {
  key: string;
  label: string;
  hint: string;
}

export interface DroppedFileInfo {
  name: string;
  path: string;
  size_text: string;
  ext: string;
  default_partition: string;
  default_dest: string;
  actions: DropActionItem[];
}

export interface ToastItem {
  id: string;
  kind: "success" | "error" | "warning" | "info";
  title: string;
  message?: string;
}

export interface RunLogEntry {
  filename: string;
  path: string;
  size_bytes: number;
  size_text: string;
  modified_ts: number;
  modified_text: string;
  status: "ok" | "fail" | "aborted" | "running" | "info";
  codename: string;
}

export interface InitialState {
  platform: string;
  os_label: string;
  language: LanguageCode;
  languages: LanguageCode[];
  translations: Record<string, { vi?: string }>;
  theme: ThemeMode;
  tools: ToolsStatus;
  devices: DeviceEntry[];
  active_serial: string | null;
  device_info: DeviceInfo | null;
  rom: RomPackage | null;
  flash: {
    state: FlashVisualState;
    progress: number;
    steps: FlashStep[];
    elapsed_sec: number;
  };
  romlib: {
    dest: string;
    has_7z: boolean;
    busy: boolean;
    entries: RomLibEntry[];
    output_folder: string;
    pending_config: string;
  };
  scrcpy: {
    path: string;
    running: boolean;
  };
}
